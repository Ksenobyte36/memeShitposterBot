"""Handlers: приём фото в топике и обработка голосов."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.config import Config
from bot.services.moderation import VOTE_PREFIX, ModerationService
from bot.services.stats import StatsService

log = logging.getLogger(__name__)

router = Router(name="moderation")


def setup(config: Config, moderation: ModerationService, stats: StatsService) -> Router:
    """Привязать конфиг и сервисы к роутеру."""

    @router.message(F.photo | F.video | F.animation)
    async def on_media(message: Message) -> None:
        if message.chat.id != config.telegram.source_chat_id:
            log.debug("Пропущено медиа: чат %s != %s", message.chat.id, config.telegram.source_chat_id)
            return
        if message.message_thread_id != config.telegram.source_topic_id:
            log.debug("Пропущено медиа: топик %s != %s", message.message_thread_id, config.telegram.source_topic_id)
            return
        if not message.from_user:
            return
        kind = "фото" if message.photo else ("видео" if message.video else "гифка")
        log.info("Медиа (%s): msg %s в топике %s", kind, message.message_id, message.message_thread_id)
        await moderation.handle_media(message)

    @router.callback_query(F.data.startswith(f"{VOTE_PREFIX}:"))
    async def on_vote(callback: CallbackQuery) -> None:
        await moderation.handle_vote(callback)

    @router.message(Command("status"))
    async def on_status(message: Message) -> None:
        if message.chat.id != config.telegram.source_chat_id:
            return
        log.info("Команда /status от user=%s", message.from_user.id if message.from_user else "?")
        pending = moderation.state.pending()
        lines = [f"📊 Ожидают решения: {len(pending)}"]
        for s in pending:
            lines.append(
                f"• id {s.id}: ✅{s.votes_for}/❌{s.votes_against}, "
                f"дедлайн {s.deadline.strftime('%H:%M')} UTC"
            )
        await message.answer("\n".join(lines))

    @router.message(Command("stats"))
    async def on_stats(message: Message) -> None:
        if message.chat.id != config.telegram.source_chat_id:
            return
        log.info("Команда /stats от user=%s", message.from_user.id if message.from_user else "?")
        try:
            await stats.send_report(mark_sent=False)  # ручной вызов не сбрасывает таймер автоотчёта
        except Exception:  # noqa: BLE001
            log.exception("Не удалось отправить статистику")
            await message.answer("⚠️ Не удалось сформировать статистику")

    return router
