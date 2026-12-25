from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest
from aiogram.types import CallbackQuery, Chat, Message, User

from balda.middlewares import DENIED_TEXT, PRIVATE_ONLY_TEXT, AccessMiddleware

ALLOWED = frozenset({1001, 2002})


class FakeMessageEvent:
    def __init__(self, user_id: int, chat_type: str = "private") -> None:
        self.from_user = SimpleNamespace(id=user_id)
        self.chat = SimpleNamespace(type=chat_type)
        self.answers: list[str] = []

    async def answer(self, text: str, **kwargs) -> None:
        self.answers.append(text)


def make_callback(user_id: int, chat_type: str = "private") -> CallbackQuery:
    user = User(id=user_id, is_bot=False, first_name="Tester")
    chat = Chat(id=user_id, type=chat_type)
    message = Message(
        message_id=1,
        date=datetime(2026, 12, 25, 12, 0),
        chat=chat,
        from_user=user,
        text="menu",
    )
    return CallbackQuery(
        id=f"cb-{user_id}-{chat_type}",
        from_user=user,
        chat_instance="chat-instance",
        message=message,
        data="menu:main",
    )


@pytest.fixture
def handler_calls() -> list[object]:
    return []


@pytest.fixture
def make_handler(handler_calls):
    async def handler(event, data):
        handler_calls.append(event)
        return "handled"

    return handler


@pytest.fixture
def callback_answers(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None, bool | None]]:
    answers: list[tuple[str, str | None, bool | None]] = []

    async def fake_answer(self, text=None, show_alert=None, **kwargs):
        answers.append((self.id, text, show_alert))
        return True

    monkeypatch.setattr(CallbackQuery, "answer", fake_answer)
    return answers


async def test_allowed_private_message_passes(make_handler, handler_calls) -> None:
    event = FakeMessageEvent(1001, "private")
    mw = AccessMiddleware(ALLOWED)

    result = await mw(handler=make_handler, event=event, data={})

    assert result == "handled"
    assert handler_calls == [event]
    assert event.answers == []


@pytest.mark.parametrize("user_id", [9999, None])
async def test_denied_private_message_gets_denial_without_handler(
    make_handler, handler_calls, user_id
) -> None:
    event = FakeMessageEvent(user_id, "private")
    mw = AccessMiddleware(ALLOWED)

    result = await mw(handler=make_handler, event=event, data={})

    assert result is None
    assert handler_calls == []
    assert event.answers == [DENIED_TEXT]


@pytest.mark.parametrize("user_id", [1001, 9999])
@pytest.mark.parametrize("chat_type", ["group", "supergroup", "channel"])
async def test_non_private_messages_are_ignored_silently(
    make_handler, handler_calls, user_id, chat_type
) -> None:
    event = FakeMessageEvent(user_id, chat_type)
    mw = AccessMiddleware(ALLOWED)

    result = await mw(handler=make_handler, event=event, data={})

    assert result is None
    assert handler_calls == []
    assert event.answers == []


async def test_allowed_private_callback_passes(
    make_handler, handler_calls, callback_answers
) -> None:
    event = make_callback(2002, "private")
    mw = AccessMiddleware(ALLOWED)

    result = await mw(handler=make_handler, event=event, data={})

    assert result == "handled"
    assert handler_calls == [event]
    assert callback_answers == []


async def test_denied_callback_gets_alert_without_handler(
    make_handler, handler_calls, callback_answers
) -> None:
    event = make_callback(9999, "private")
    mw = AccessMiddleware(ALLOWED)

    result = await mw(handler=make_handler, event=event, data={})

    assert result is None
    assert handler_calls == []
    assert callback_answers == [(event.id, DENIED_TEXT, True)]


@pytest.mark.parametrize(
    ("user_id", "expected_text"),
    [(1001, PRIVATE_ONLY_TEXT), (9999, DENIED_TEXT)],
)
async def test_callback_in_group_is_rejected(
    make_handler, handler_calls, callback_answers, user_id, expected_text
) -> None:
    event = make_callback(user_id, "supergroup")
    mw = AccessMiddleware(ALLOWED)

    result = await mw(handler=make_handler, event=event, data={})

    assert result is None
    assert handler_calls == []
    assert callback_answers == [(event.id, expected_text, True)]


async def test_callback_without_message_is_rejected(
    make_handler, handler_calls, callback_answers
) -> None:
    user = User(id=1001, is_bot=False, first_name="Tester")
    event = CallbackQuery(
        id="cb-no-message",
        from_user=user,
        chat_instance="ci",
        data="menu:main",
    )
    mw = AccessMiddleware(ALLOWED)

    result = await mw(handler=make_handler, event=event, data={})

    assert result is None
    assert handler_calls == []
    assert callback_answers == [(event.id, PRIVATE_ONLY_TEXT, True)]
