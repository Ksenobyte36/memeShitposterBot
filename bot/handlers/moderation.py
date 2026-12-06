"""Handlers: приём фото в топике и обработка голосов."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.config import Config
from bot.services.moderation import VOTE_PREFIX, ModerationService

log = logging.getLogger(__name__)

router = Router(name="moderation")


def setup(config: Config, moderation: ModerationService) -> Router:
    """Привязать конфиг и сервис к роутеру."""

    @router.message(F.photo)
    async def on_photo(message: Message) -> None:
        if message.chat.id != config.telegram.source_chat_id:
            return
        if message.message_thread_id != config.telegram.source_topic_id:
            return
        if not message.from_user:
            return
        log.info("Мем: msg %s в топике %s", message.message_id, message.message_thread_id)
        await moderation.handle_photo(message)

    @router.callback_query(F.data.startswith(f"{VOTE_PREFIX}:"))
    async def on_vote(callback: CallbackQuery) -> None:
        await moderation.handle_vote(callback)

    @router.message(Command("status"))
    async def on_status(message: Message) -> None:
        if message.chat.id != config.telegram.source_chat_id:
            return
        pending = moderation.state.pending()
        lines = [f"📊 Ожидают решения: {len(pending)}"]
        for s in pending:
            lines.append(
                f"• id {s.id}: ✅{s.votes_for}/❌{s.votes_against}, "
                f"дедлайн {s.deadline.strftime('%H:%M')} UTC"
            )
        await message.answer("\n".join(lines))

    return router
