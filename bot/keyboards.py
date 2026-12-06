"""Inline-клавиатура голосования."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.models import VOTE_AGAINST, VOTE_FOR


def vote_keyboard(submission_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Смешно", callback_data=f"vote:{submission_id}:{VOTE_FOR}"),
                InlineKeyboardButton(text="❌ Не смешно", callback_data=f"vote:{submission_id}:{VOTE_AGAINST}"),
            ]
        ]
    )


def empty_keyboard() -> InlineKeyboardMarkup:
    """Пустая клавиатура — очищает кнопки после принятия решения.

    (Кнопки без callback_data Telegram не принимает — "Text buttons are not allowed".)
    """
    return InlineKeyboardMarkup(inline_keyboard=[])
