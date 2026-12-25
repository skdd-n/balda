from __future__ import annotations

import html
from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from .config import Settings
from .db import WalletDB
from .keyboards import (
    CB_ADD_DEPOSIT,
    CB_ADD_EXPENSE,
    CB_BALANCE,
    CB_CANCEL,
    CB_HISTORY_PREFIX,
    CB_MAIN,
    balance_keyboard,
    cancel_keyboard,
    history_keyboard,
    main_menu_keyboard,
)
from .models import (
    DEFAULT_DEPOSIT_TITLE,
    DEFAULT_EXPENSE_TITLE,
    HISTORY_KINDS,
    KIND_DEPOSIT,
    KIND_EXPENSE,
)
from .money import EntryParseError, parse_entry
from .texts import (
    deposit_saved_notice,
    expense_saved_notice,
    render_balance,
    render_deposit_prompt,
    render_expense_prompt,
    render_history,
    render_main,
)

STALE_CALLBACK_TEXT = "Сообщение устарело. Открой /menu."
PROMPT_CANCELLED_TEXT = "✖️ Ввод отменён"
PROMPT_DONE_TEXT = "✅ Записано"


class WalletForm(StatesGroup):
    expense = State()
    deposit = State()


# --------------------------------------------------------------------- helpers


async def _edit_callback_message(
    callback: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> bool:
    message = callback.message
    if not isinstance(message, Message):
        return False
    try:
        await message.edit_text(text=text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return True
        raise
    return True


async def _finish_callback(callback: CallbackQuery, ok: bool) -> None:
    if ok:
        await callback.answer()
    else:
        await callback.answer(STALE_CALLBACK_TEXT, show_alert=True)


async def _dismiss_prompt(bot: Bot | None, data: dict[str, Any], text: str) -> None:
    chat_id = data.get("prompt_chat_id")
    message_id = data.get("prompt_message_id")
    if bot is None or not isinstance(chat_id, int) or not isinstance(message_id, int):
        return
    try:
        await bot.edit_message_text(chat_id=chat_id, message_id=message_id, text=text)
    except TelegramAPIError:
        pass


def _parse_history_callback(data: str) -> tuple[str, int] | None:
    parts = data.split(":")
    if len(parts) != 3 or parts[0] != "hist":
        return None
    screen, raw_page = parts[1], parts[2]
    if screen not in HISTORY_KINDS:
        return None
    try:
        page = int(raw_page)
    except ValueError:
        return None
    return screen, max(1, page)


def _today_summary(db: WalletDB, settings: Settings, user_id: int):
    return db.get_summary(user_id, settings.today())


# --------------------------------------------------------------------- commands


async def cmd_menu(
    message: Message,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
) -> None:
    data = await state.get_data()
    await state.clear()
    await _dismiss_prompt(message.bot, data, PROMPT_CANCELLED_TEXT)

    summary = _today_summary(db, settings, message.from_user.id)
    await message.answer(
        render_main(summary, settings.currency),
        reply_markup=main_menu_keyboard(),
    )


# -------------------------------------------------------------------- callbacks


async def cb_main(
    callback: CallbackQuery,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
) -> None:
    await state.clear()
    summary = _today_summary(db, settings, callback.from_user.id)
    ok = await _edit_callback_message(
        callback,
        render_main(summary, settings.currency),
        main_menu_keyboard(),
    )
    await _finish_callback(callback, ok)


async def cb_balance(
    callback: CallbackQuery,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
) -> None:
    await state.clear()
    summary = _today_summary(db, settings, callback.from_user.id)
    ok = await _edit_callback_message(
        callback,
        render_balance(summary, settings.currency),
        balance_keyboard(),
    )
    await _finish_callback(callback, ok)


async def cb_add_expense(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    await state.clear()
    ok = await _edit_callback_message(
        callback,
        render_expense_prompt(settings.currency),
        cancel_keyboard(),
    )
    if ok and isinstance(callback.message, Message):
        await state.set_state(WalletForm.expense)
        await state.update_data(
            prompt_chat_id=callback.message.chat.id,
            prompt_message_id=callback.message.message_id,
        )
    await _finish_callback(callback, ok)


async def cb_add_deposit(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    await state.clear()
    ok = await _edit_callback_message(
        callback,
        render_deposit_prompt(settings.currency),
        cancel_keyboard(),
    )
    if ok and isinstance(callback.message, Message):
        await state.set_state(WalletForm.deposit)
        await state.update_data(
            prompt_chat_id=callback.message.chat.id,
            prompt_message_id=callback.message.message_id,
        )
    await _finish_callback(callback, ok)


async def cb_cancel(
    callback: CallbackQuery,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
) -> None:
    await state.clear()
    summary = _today_summary(db, settings, callback.from_user.id)
    ok = await _edit_callback_message(
        callback,
        render_main(summary, settings.currency),
        main_menu_keyboard(),
    )
    await _finish_callback(callback, ok)


async def cb_history(
    callback: CallbackQuery,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
) -> None:
    parsed = _parse_history_callback(callback.data or "")
    if parsed is None:
        await callback.answer(STALE_CALLBACK_TEXT, show_alert=True)
        return

    screen, page = parsed
    await state.clear()
    history = db.list_transactions(
        callback.from_user.id,
        HISTORY_KINDS[screen],
        page=page,
        page_size=settings.history_page_size,
    )
    ok = await _edit_callback_message(
        callback,
        render_history(screen, history, settings.currency),
        history_keyboard(screen, history.page, history.total_pages),
    )
    await _finish_callback(callback, ok)


async def cb_unknown(callback: CallbackQuery) -> None:
    await callback.answer(STALE_CALLBACK_TEXT, show_alert=True)


# --------------------------------------------------------------- text input


async def _handle_entry(
    message: Message,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
    *,
    kind: str,
) -> None:
    is_expense = kind == KIND_EXPENSE
    default_title = DEFAULT_EXPENSE_TITLE if is_expense else DEFAULT_DEPOSIT_TITLE

    try:
        parsed = parse_entry(
            message.text or "",
            default_title=default_title,
            currency=settings.currency,
        )
    except EntryParseError as exc:
        await message.answer(
            f"❌ {html.escape(str(exc), quote=False)}\n\n"
            "Попробуй ещё раз или нажми «Отмена» в сообщении выше "
            "(либо отправь /cancel)."
        )
        return

    now = settings.now()
    local_date = now.date()

    if is_expense:
        db.add_expense(
            message.from_user.id,
            parsed.amount_cents,
            parsed.title,
            local_date,
        )
        notice = expense_saved_notice(parsed.title, parsed.amount_cents, settings.currency)
    else:
        db.add_deposit(
            message.from_user.id,
            parsed.amount_cents,
            parsed.title,
            local_date,
        )
        notice = deposit_saved_notice(parsed.title, parsed.amount_cents, settings.currency)

    data = await state.get_data()
    await state.clear()
    await _dismiss_prompt(message.bot, data, PROMPT_DONE_TEXT)

    summary = db.get_summary(message.from_user.id, local_date)
    await message.answer(
        render_main(summary, settings.currency, notice=notice),
        reply_markup=main_menu_keyboard(),
    )


async def process_expense_text(
    message: Message,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
) -> None:
    await _handle_entry(message, state, db, settings, kind=KIND_EXPENSE)


async def process_deposit_text(
    message: Message,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
) -> None:
    await _handle_entry(message, state, db, settings, kind=KIND_DEPOSIT)


async def unknown_command(
    message: Message,
    state: FSMContext,
    db: WalletDB,
    settings: Settings,
) -> None:
    data = await state.get_data()
    await state.clear()
    await _dismiss_prompt(message.bot, data, PROMPT_CANCELLED_TEXT)

    summary = _today_summary(db, settings, message.from_user.id)
    await message.answer(
        render_main(
            summary,
            settings.currency,
            notice="Неизвестная команда. Вот главное меню:",
        ),
        reply_markup=main_menu_keyboard(),
    )


async def process_expense_non_text(message: Message) -> None:
    await message.answer(
        "Нужен текст: сумма и название. Например: <code>12.50 Кофе</code>\n\n"
        "/cancel — отменить ввод."
    )


async def process_deposit_non_text(message: Message) -> None:
    await message.answer(
        "Нужен текст: сумма и, если хочешь, название. Например: "
        "<code>20 Подарок</code>\n\n"
        "/cancel — отменить ввод."
    )


async def plain_text(
    message: Message,
    db: WalletDB,
    settings: Settings,
) -> None:
    summary = _today_summary(db, settings, message.from_user.id)
    await message.answer(
        render_main(
            summary,
            settings.currency,
            notice="ℹ️ Чтобы добавить операцию, выбери действие в меню.",
        ),
        reply_markup=main_menu_keyboard(),
    )


async def other_content(message: Message) -> None:
    await message.answer(
        "Я понимаю только текст и кнопки меню. Открой /menu, чтобы выбрать действие."
    )


# --------------------------------------------------------------------- router


def build_router() -> Router:
    router = Router(name="wallet")

    router.message.register(cmd_menu, CommandStart())
    router.message.register(cmd_menu, Command("menu"))
    router.message.register(cmd_menu, Command("cancel"))

    router.message.register(
        process_expense_text,
        WalletForm.expense,
        F.text,
        ~F.text.startswith("/"),
    )
    router.message.register(
        process_deposit_text,
        WalletForm.deposit,
        F.text,
        ~F.text.startswith("/"),
    )

    router.message.register(unknown_command, F.text.startswith("/"))

    router.message.register(process_expense_non_text, WalletForm.expense)
    router.message.register(process_deposit_non_text, WalletForm.deposit)

    router.message.register(plain_text, F.text)
    router.message.register(other_content)

    router.callback_query.register(cb_main, F.data == CB_MAIN)
    router.callback_query.register(cb_balance, F.data == CB_BALANCE)
    router.callback_query.register(cb_add_expense, F.data == CB_ADD_EXPENSE)
    router.callback_query.register(cb_add_deposit, F.data == CB_ADD_DEPOSIT)
    router.callback_query.register(cb_cancel, F.data == CB_CANCEL)
    router.callback_query.register(cb_history, F.data.startswith(CB_HISTORY_PREFIX))
    router.callback_query.register(cb_unknown)

    return router
