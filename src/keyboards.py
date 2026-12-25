from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

CB_MAIN = "menu:main"
CB_BALANCE = "menu:balance"
CB_ADD_EXPENSE = "flow:expense"
CB_ADD_DEPOSIT = "flow:deposit"
CB_CANCEL = "flow:cancel"
CB_HISTORY_PREFIX = "hist:"


def history_callback(screen: str, page: int = 1) -> str:
    return f"{CB_HISTORY_PREFIX}{screen}:{page}"


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💳 Баланс", callback_data=CB_BALANCE),
                InlineKeyboardButton(text="➕ Добавить трату", callback_data=CB_ADD_EXPENSE),
            ],
            [
                InlineKeyboardButton(text="💵 Пополнить", callback_data=CB_ADD_DEPOSIT),
                InlineKeyboardButton(
                    text="📤 Мои траты", callback_data=history_callback("expenses")
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📥 Получения", callback_data=history_callback("incomes")
                ),
                InlineKeyboardButton(text="🔄 Обновить", callback_data=CB_MAIN),
            ],
        ]
    )


def cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="✖️ Отмена", callback_data=CB_CANCEL)]]
    )


def balance_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Обновить", callback_data=CB_BALANCE),
                InlineKeyboardButton(text="🏠 В меню", callback_data=CB_MAIN),
            ]
        ]
    )


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🏠 В меню", callback_data=CB_MAIN)]]
    )


def history_keyboard(screen: str, page: int, total_pages: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if screen == "incomes":
        rows.append(
            [
                InlineKeyboardButton(
                    text="✅ Показывать ежедневные",
                    callback_data=history_callback("deposits", 1),
                )
            ]
        )
    elif screen == "deposits":
        rows.append(
            [
                InlineKeyboardButton(
                    text="⬜ Показывать ежедневные",
                    callback_data=history_callback("incomes", 1),
                )
            ]
        )

    nav: list[InlineKeyboardButton] = []
    if page > 1:
        nav.append(
            InlineKeyboardButton(text="⬅️ Назад", callback_data=history_callback(screen, page - 1))
        )
    if page < total_pages:
        nav.append(
            InlineKeyboardButton(text="Вперёд ➡️", callback_data=history_callback(screen, page + 1))
        )
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="🏠 В меню", callback_data=CB_MAIN)])
    return InlineKeyboardMarkup(inline_keyboard=rows)
