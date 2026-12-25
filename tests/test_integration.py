from __future__ import annotations

from datetime import timedelta

import pytest
from aiogram.methods import AnswerCallbackQuery
from aiogram.test import Blueprint, BotTestEnvironment, UserActor, default_blueprint

from balda.app import create_dispatcher
from balda.config import Settings
from balda.db import WalletDB
from balda.handlers import WalletForm
from balda.keyboards import (
    CB_ADD_DEPOSIT,
    CB_ADD_EXPENSE,
    CB_BALANCE,
    CB_CANCEL,
    CB_MAIN,
    history_callback,
)
from balda.middlewares import DENIED_TEXT
from balda.models import KIND_EXPENSE
from balda.texts import format_date

# --------------------------------------------------------------------- fixtures


@pytest.fixture
def bot_blueprint() -> Blueprint:
    bp = default_blueprint()
    alice = bp.users[0]
    bob = bp.add_user("Bob", id=alice.id + 1)
    stranger = bp.add_user("Stranger", id=alice.id + 2)
    bp.add_private_chat(bob)
    bp.add_private_chat(stranger)
    bp.add_group(
        title="Test group",
        members={alice: "member", bob: "member", stranger: "member"},
        bot_status="member",
    )
    return bp


@pytest.fixture
def bot_settings(bot_blueprint: Blueprint, tmp_path) -> Settings:
    alice, bob, _stranger = bot_blueprint.users[:3]
    return Settings(
        bot_token="123456:TEST_TOKEN",
        allowed_user_ids=frozenset({alice.id, bob.id}),
        timezone="Europe/Minsk",
        daily_accrual_cents=500,
        currency="BYN",
        db_path=tmp_path / "integration.sqlite3",
        history_page_size=2,
    )


@pytest.fixture
def bot_db(bot_settings: Settings):
    database = WalletDB(bot_settings.db_path)
    today = bot_settings.today()
    database.sync_users(bot_settings.allowed_user_ids, today)

    database.accrue_daily(bot_settings.allowed_user_ids, today, 500)
    try:
        yield database
    finally:
        database.close()


@pytest.fixture
def bot_dispatcher(bot_db: WalletDB, bot_settings: Settings):
    return create_dispatcher(bot_db, bot_settings)


# ---------------------------------------------------------------------- helpers


def actors(env: BotTestEnvironment, blueprint: Blueprint) -> tuple[UserActor, UserActor, UserActor]:
    alice_spec, bob_spec, stranger_spec = blueprint.users[:3]
    return env.user(alice_spec), env.user(bob_spec), env.user(stranger_spec)


def bot_messages(env: BotTestEnvironment, actor: UserActor):
    return [
        message
        for message in actor.chat.messages
        if message.from_user is not None and message.from_user.id == env.bot.id
    ]


def last_bot_message(env: BotTestEnvironment, actor: UserActor):
    messages = bot_messages(env, actor)
    assert messages, "Бот ещё не отправлял сообщений в этот чат"
    return messages[-1]


def message_by_id(actor: UserActor, message_id: int):
    for message in actor.chat.messages:
        if message.message_id == message_id:
            return message
    raise AssertionError(f"Сообщение {message_id} не найдено")


def button_callbacks(message) -> list[str]:
    if message.reply_markup is None:
        return []
    return [
        button.callback_data
        for row in message.reply_markup.inline_keyboard
        for button in row
        if button.callback_data is not None
    ]


def button_texts(message) -> dict[str, str]:
    if message.reply_markup is None:
        return {}
    return {
        button.callback_data: button.text
        for row in message.reply_markup.inline_keyboard
        for button in row
        if button.callback_data is not None
    }


def assert_route_ok(env: BotTestEnvironment) -> None:
    route = env.last_route
    assert route is not None
    assert route.exception is None, route.describe() if route.exception else ""


# ------------------------------------------------------------------------ tests


async def test_start_menu_and_access_control(
    bot_env: BotTestEnvironment, bot_blueprint: Blueprint
) -> None:
    alice, bob, stranger = actors(bot_env, bot_blueprint)

    await alice.send("/start")
    assert_route_ok(bot_env)
    menu = last_bot_message(bot_env, alice)

    assert "💼 <b>Твой кошелёк</b>" in menu.text
    assert "💰 Баланс: <b>5,00 BYN</b>" in menu.text
    assert "📥 Получено всего: <b>5,00 BYN</b>" in menu.text
    assert "📤 Потрачено всего: <b>0,00 BYN</b>" in menu.text
    assert "🔥 Стрик без трат: <b>1 день</b> подряд" in menu.text
    assert "🏆 Рекорд без трат: <b>1 день</b>" in menu.text
    assert set(button_callbacks(menu)) == {
        CB_BALANCE,
        CB_ADD_EXPENSE,
        CB_ADD_DEPOSIT,
        history_callback("expenses"),
        history_callback("incomes"),
        CB_MAIN,
    }

    await bob.send("/start")
    bob_menu = last_bot_message(bot_env, bob)
    assert "Баланс: <b>5,00 BYN</b>" in bob_menu.text

    await stranger.send("/start")
    denial = last_bot_message(bot_env, stranger)
    assert denial.text == DENIED_TEXT
    assert denial.reply_markup is None
    assert "5,00 BYN" not in denial.text
    await stranger.send("12.50 Кофе")
    assert last_bot_message(bot_env, stranger).text == DENIED_TEXT

    expense_page = bot_env.dispatcher.workflow_data["db"].list_transactions(
        stranger.user.id, (KIND_EXPENSE,), page=1, page_size=10
    )
    assert expense_page.total_count == 0


async def test_group_messages_are_ignored(
    bot_env: BotTestEnvironment, bot_blueprint: Blueprint
) -> None:
    alice, _bob, stranger = actors(bot_env, bot_blueprint)
    group_spec = next(chat for chat in bot_blueprint.chats if chat.title == "Test group")
    group_chat = bot_env.chat(group_spec.id)

    await alice.in_(group_spec.id).send("/start")
    await alice.in_(group_spec.id).send("12.50 Кофе")
    await stranger.in_(group_spec.id).send("/start")

    bot_replies = [
        message
        for message in group_chat.messages
        if message.from_user is not None and message.from_user.id == bot_env.bot.id
    ]
    assert bot_replies == []


async def test_expense_and_deposit_flows(
    bot_env: BotTestEnvironment,
    bot_blueprint: Blueprint,
    bot_settings: Settings,
    bot_db: WalletDB,
) -> None:
    alice, _bob, _stranger = actors(bot_env, bot_blueprint)
    today = bot_settings.today()

    await alice.send("/start")
    menu = last_bot_message(bot_env, alice)

    await alice.click(CB_ADD_EXPENSE, message=menu)
    assert_route_ok(bot_env)
    prompt = last_bot_message(bot_env, alice)
    assert prompt.message_id == menu.message_id
    assert "➕ <b>Новая трата</b>" in prompt.text
    assert button_callbacks(prompt) == [CB_CANCEL]
    assert await alice.state().get_state() == WalletForm.expense.state

    await alice.send("abc")
    error = last_bot_message(bot_env, alice)
    assert "❌ Не понял сумму. Напиши так: 12.50 Кофе" in error.text
    assert await alice.state().get_state() == WalletForm.expense.state
    assert button_callbacks(message_by_id(alice, prompt.message_id)) == [CB_CANCEL]

    await alice.send("12.50 Кофе")
    assert_route_ok(bot_env)
    menu = last_bot_message(bot_env, alice)
    assert "✅ Трата записана: Кофе — <b>12,50 BYN</b>" in menu.text
    assert "💰 Баланс: <b>-7,50 BYN</b>" in menu.text
    assert "📥 Получено всего: <b>5,00 BYN</b>" in menu.text
    assert "📤 Потрачено всего: <b>12,50 BYN</b>" in menu.text
    assert "🔥 Стрик без трат: <b>0 дней</b> подряд" in menu.text
    assert "🏆 Рекорд без трат: <b>0 дней</b>" in menu.text
    assert await alice.state().get_state() is None
    old_prompt = message_by_id(alice, prompt.message_id)
    assert old_prompt.text == "✅ Записано"
    assert button_callbacks(old_prompt) == []
    assert menu.message_id != prompt.message_id

    summary = bot_db.get_summary(alice.user.id, today)
    assert summary.balance_cents == -750
    assert summary.spent_cents == 1250
    assert summary.expense_count == 1
    assert summary.streak_days == 0
    assert summary.best_streak_days == 0

    await alice.click(CB_ADD_DEPOSIT, message=menu)
    prompt = last_bot_message(bot_env, alice)
    assert prompt.message_id == menu.message_id
    assert "💵 <b>Пополнение баланса</b>" in prompt.text
    assert button_callbacks(prompt) == [CB_CANCEL]
    assert await alice.state().get_state() == WalletForm.deposit.state

    await alice.send("20 Подарок")
    assert_route_ok(bot_env)
    menu = last_bot_message(bot_env, alice)
    assert "✅ Пополнение записано: Подарок — <b>+20,00 BYN</b>" in menu.text
    assert "💰 Баланс: <b>12,50 BYN</b>" in menu.text
    assert "📥 Получено всего: <b>25,00 BYN</b>" in menu.text
    assert "📤 Потрачено всего: <b>12,50 BYN</b>" in menu.text
    assert "🔥 Стрик без трат: <b>0 дней</b> подряд" in menu.text
    assert await alice.state().get_state() is None
    assert message_by_id(alice, prompt.message_id).text == "✅ Записано"

    await alice.click(CB_ADD_DEPOSIT, message=menu)
    await alice.send("10")
    menu = last_bot_message(bot_env, alice)
    assert "✅ Пополнение записано: Пополнение — <b>+10,00 BYN</b>" in menu.text
    assert "💰 Баланс: <b>22,50 BYN</b>" in menu.text
    assert "📥 Получено всего: <b>35,00 BYN</b>" in menu.text

    summary = bot_db.get_summary(alice.user.id, today)
    assert summary.balance_cents == 2250
    assert summary.received_cents == 3500
    assert summary.spent_cents == 1250
    assert summary.deposit_cents == 3000
    assert summary.deposit_count == 2
    assert summary.expense_count == 1

    await alice.click(CB_ADD_EXPENSE, message=menu)
    prompt = last_bot_message(bot_env, alice)
    assert await alice.state().get_state() == WalletForm.expense.state
    await alice.click(CB_CANCEL, message=prompt)
    assert_route_ok(bot_env)
    menu = last_bot_message(bot_env, alice)
    assert menu.message_id == prompt.message_id
    assert "💼 <b>Твой кошелёк</b>" in menu.text
    assert set(button_callbacks(menu)) == {
        CB_BALANCE,
        CB_ADD_EXPENSE,
        CB_ADD_DEPOSIT,
        history_callback("expenses"),
        history_callback("incomes"),
        CB_MAIN,
    }
    assert await alice.state().get_state() is None

    await alice.send("1 Кофе")
    hint = last_bot_message(bot_env, alice)
    assert hint.text.startswith("ℹ️ Чтобы добавить операцию, выбери действие в меню.")
    assert "Баланс: <b>22,50 BYN</b>" in hint.text
    assert bot_db.get_summary(alice.user.id, today).expense_count == 1


async def test_commands_cancel_unknown_and_callback_answer(
    bot_env: BotTestEnvironment,
    bot_blueprint: Blueprint,
) -> None:
    alice, _bob, _stranger = actors(bot_env, bot_blueprint)

    await alice.send("/start")
    menu = last_bot_message(bot_env, alice)

    await alice.click(CB_ADD_EXPENSE, message=menu)
    prompt = last_bot_message(bot_env, alice)
    await alice.send("/cancel")
    assert_route_ok(bot_env)
    menu = last_bot_message(bot_env, alice)
    assert menu.message_id != prompt.message_id
    assert "💼 <b>Твой кошелёк</b>" in menu.text
    assert await alice.state().get_state() is None
    old_prompt = message_by_id(alice, prompt.message_id)
    assert old_prompt.text == "✖️ Ввод отменён"
    assert button_callbacks(old_prompt) == []

    await alice.click(CB_ADD_EXPENSE, message=menu)
    prompt = last_bot_message(bot_env, alice)
    await alice.send("/unknown")
    assert_route_ok(bot_env)
    menu = last_bot_message(bot_env, alice)
    assert menu.text.startswith("Неизвестная команда. Вот главное меню:")
    assert await alice.state().get_state() is None
    assert message_by_id(alice, prompt.message_id).text == "✖️ Ввод отменён"

    await alice.send("/menu")
    assert "💼 <b>Твой кошелёк</b>" in last_bot_message(bot_env, alice).text


async def test_balance_screen_and_refresh_message_not_modified(
    bot_env: BotTestEnvironment,
    bot_blueprint: Blueprint,
) -> None:
    alice, _bob, _stranger = actors(bot_env, bot_blueprint)

    await alice.send("/start")
    menu = last_bot_message(bot_env, alice)

    await alice.click(CB_BALANCE, message=menu)
    assert_route_ok(bot_env)
    balance = last_bot_message(bot_env, alice)
    assert balance.message_id == menu.message_id
    assert "💳 <b>Баланс</b>" in balance.text
    assert "💰 Сейчас на балансе: <b>5,00 BYN</b>" in balance.text
    assert "• Ежедневные начисления: 5,00 BYN (1 начисление)" in balance.text
    assert "• Пополнения: 0,00 BYN (0 пополнений)" in balance.text
    assert "📤 Потрачено всего: <b>0,00 BYN</b> (0 трат)" in balance.text
    assert "🔥 Стрик без трат: <b>1 день</b> подряд" in balance.text
    assert "🏆 Рекорд без трат: <b>1 день</b>" in balance.text
    assert set(button_callbacks(balance)) == {CB_BALANCE, CB_MAIN}

    await alice.click(CB_BALANCE, message=balance)
    assert_route_ok(bot_env)
    last_answer = bot_env.calls.last(AnswerCallbackQuery)
    assert last_answer.text is None
    assert last_answer.show_alert is not True

    await alice.click(CB_MAIN, message=balance)
    assert_route_ok(bot_env)
    menu = last_bot_message(bot_env, alice)
    assert menu.message_id == balance.message_id
    assert "💼 <b>Твой кошелёк</b>" in menu.text
    await alice.click(CB_MAIN, message=menu)
    assert_route_ok(bot_env)
    last_answer = bot_env.calls.last(AnswerCallbackQuery)
    assert last_answer.text is None
    assert last_answer.show_alert is not True


async def test_history_screens_pagination_and_isolation(
    bot_env: BotTestEnvironment,
    bot_blueprint: Blueprint,
    bot_settings: Settings,
    bot_db: WalletDB,
) -> None:
    alice, bob, _stranger = actors(bot_env, bot_blueprint)
    today = bot_settings.today()
    yesterday = today - timedelta(days=1)
    day_before = today - timedelta(days=2)

    bot_db.add_deposit(alice.user.id, 1000, "Подарок", today)
    bot_db.add_deposit(alice.user.id, 2000, "Премия", yesterday)
    bot_db.add_expense(alice.user.id, 100, "Кофе", day_before)
    bot_db.add_expense(alice.user.id, 250, "Обед", today)
    bot_db.add_expense(alice.user.id, 300, "Такси", today)
    bot_db.add_expense(alice.user.id, 400, "Книга", yesterday)

    await alice.send("/start")
    menu = last_bot_message(bot_env, alice)

    await alice.click(history_callback("expenses"), message=menu)
    assert_route_ok(bot_env)
    page1 = last_bot_message(bot_env, alice)
    assert page1.message_id == menu.message_id
    assert "📤 <b>Мои траты</b>" in page1.text
    assert "Всего: <b>10,50 BYN</b> · 4 траты" in page1.text
    assert f"{format_date(today.isoformat())} - Такси - 3,00 BYN" in page1.text
    assert f"{format_date(today.isoformat())} - Обед - 2,50 BYN" in page1.text
    assert page1.text.index("Такси") < page1.text.index("Обед")
    assert "Книга" not in page1.text
    assert "Страница 1 из 2" in page1.text
    assert set(button_callbacks(page1)) == {history_callback("expenses", 2), CB_MAIN}

    await alice.click(history_callback("expenses", 2), message=page1)
    assert_route_ok(bot_env)
    page2 = last_bot_message(bot_env, alice)
    assert page2.message_id == page1.message_id
    assert f"{format_date(yesterday.isoformat())} - Книга - 4,00 BYN" in page2.text
    assert f"{format_date(day_before.isoformat())} - Кофе - 1,00 BYN" in page2.text
    assert "Такси" not in page2.text
    assert "Страница 2 из 2" in page2.text
    assert set(button_callbacks(page2)) == {history_callback("expenses", 1), CB_MAIN}

    await alice.click(CB_MAIN, message=page2)
    menu = last_bot_message(bot_env, alice)
    assert menu.message_id == page2.message_id

    await alice.click(history_callback("incomes"), message=menu)
    assert_route_ok(bot_env)
    incomes1 = last_bot_message(bot_env, alice)
    assert incomes1.message_id == menu.message_id
    assert "📥 <b>Получения</b>" in incomes1.text
    assert "Всего: <b>35,00 BYN</b> · 3 операции" in incomes1.text
    assert f"{format_date(today.isoformat())} - Подарок - +10,00 BYN" in incomes1.text
    assert f"{format_date(today.isoformat())} - Ежедневное начисление - +5,00 BYN" in incomes1.text
    assert "Такси" not in incomes1.text
    assert "Страница 1 из 2" in incomes1.text
    assert set(button_callbacks(incomes1)) == {
        history_callback("deposits"),
        history_callback("incomes", 2),
        CB_MAIN,
    }
    assert button_texts(incomes1)[history_callback("deposits")] == "✅ Показывать ежедневные"

    await alice.click(history_callback("incomes", 2), message=incomes1)
    assert_route_ok(bot_env)
    incomes2 = last_bot_message(bot_env, alice)
    assert f"{format_date(yesterday.isoformat())} - Премия - +20,00 BYN" in incomes2.text
    assert "Ежедневное начисление" not in incomes2.text
    assert "Страница 2 из 2" in incomes2.text
    assert set(button_callbacks(incomes2)) == {
        history_callback("deposits"),
        history_callback("incomes", 1),
        CB_MAIN,
    }
    assert button_texts(incomes2)[history_callback("deposits")] == "✅ Показывать ежедневные"

    await alice.click(history_callback("deposits"), message=incomes2)
    assert_route_ok(bot_env)
    deposits = last_bot_message(bot_env, alice)
    assert deposits.message_id == incomes2.message_id
    assert "📥 <b>Пополнения</b>" in deposits.text
    assert "Всего: <b>30,00 BYN</b> · 2 пополнения" in deposits.text
    assert f"{format_date(today.isoformat())} - Подарок - +10,00 BYN" in deposits.text
    assert f"{format_date(yesterday.isoformat())} - Премия - +20,00 BYN" in deposits.text
    assert "Ежедневное начисление" not in deposits.text
    assert "Такси" not in deposits.text
    assert "Страница" not in deposits.text
    assert set(button_callbacks(deposits)) == {history_callback("incomes"), CB_MAIN}
    assert button_texts(deposits)[history_callback("incomes")] == "⬜ Показывать ежедневные"

    await alice.click(history_callback("incomes"), message=deposits)
    assert_route_ok(bot_env)
    incomes_again = last_bot_message(bot_env, alice)
    assert "📥 <b>Получения</b>" in incomes_again.text
    assert "Всего: <b>35,00 BYN</b> · 3 операции" in incomes_again.text
    assert (
        f"{format_date(today.isoformat())} - Ежедневное начисление - +5,00 BYN"
        in incomes_again.text
    )
    assert "Страница 1 из 2" in incomes_again.text
    assert set(button_callbacks(incomes_again)) == {
        history_callback("deposits"),
        history_callback("incomes", 2),
        CB_MAIN,
    }

    await bob.send("/start")
    bob_menu = last_bot_message(bot_env, bob)
    await bob.click(history_callback("expenses"), message=bob_menu)
    bob_expenses = last_bot_message(bot_env, bob)
    assert "Трат пока нет — стрик продолжается 🔥" in bob_expenses.text
    assert "Всего: <b>0,00 BYN</b> · 0 трат" in bob_expenses.text
    assert "Такси" not in bob_expenses.text
    assert set(button_callbacks(bob_expenses)) == {CB_MAIN}

    await bob.click(CB_MAIN, message=bob_expenses)
    bob_menu = last_bot_message(bot_env, bob)
    await bob.click(history_callback("incomes"), message=bob_menu)
    assert_route_ok(bot_env)
    bob_incomes = last_bot_message(bot_env, bob)
    assert "📥 <b>Получения</b>" in bob_incomes.text
    assert "Всего: <b>5,00 BYN</b> · 1 операция" in bob_incomes.text
    assert (
        f"{format_date(today.isoformat())} - Ежедневное начисление - +5,00 BYN" in bob_incomes.text
    )
    assert "Подарок" not in bob_incomes.text
    assert set(button_callbacks(bob_incomes)) == {history_callback("deposits"), CB_MAIN}

    await bob.click(history_callback("deposits"), message=bob_incomes)
    assert_route_ok(bot_env)
    bob_deposits = last_bot_message(bot_env, bob)
    assert "📥 <b>Пополнения</b>" in bob_deposits.text
    assert "Всего: <b>0,00 BYN</b> · 0 пополнений" in bob_deposits.text
    assert "Пополнений пока нет. Нажми «Показывать ежедневные»" in bob_deposits.text
    assert "Подарок" not in bob_deposits.text
    assert "Ежедневное начисление" not in bob_deposits.text
    assert set(button_callbacks(bob_deposits)) == {history_callback("incomes"), CB_MAIN}
