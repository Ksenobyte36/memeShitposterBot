"""Точка входа: сборка зависимостей, recovery, polling."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramAPIError

from bot.config import Config, load_config
from bot.handlers import moderation as moderation_handlers
from bot.keyboards import vote_keyboard
from bot.scheduler import deadline_loop, stats_loop
from bot.services.moderation import ModerationService
from bot.services.publisher import PublishService
from bot.services.state import StateStore
from bot.services.storage import StorageService
from bot.services.stats import StatsService
from bot.models import utcnow

log = logging.getLogger(__name__)


async def recover(moderation: ModerationService) -> None:
    """Recovery после перезапуска: expired-чистка и восстановление кнопок."""
    state = moderation.state
    storage = moderation.storage
    bot = moderation.bot
    chat_id = moderation.config.telegram.source_chat_id

    now = utcnow()
    for submission in state.pending():
        if submission.deadline <= now:
            log.info("Recovery: submission %d просрочен", submission.id)
            await moderation.expire_one(submission)
            continue
        # перепроверяем, живо ли сообщение с кнопками
        if submission.reply_message_id:
            try:
                await bot.edit_message_reply_markup(
                    chat_id=chat_id,
                    message_id=submission.reply_message_id,
                )
            except TelegramAPIError:
                # сообщения нет — пересылаем реплай заново
                try:
                    reply = await bot.send_message(
                        chat_id=chat_id,
                        text=moderation.pending_text(submission),
                        reply_to_message_id=submission.message_id,
                        reply_markup=vote_keyboard(submission.id),
                    )
                    submission.reply_message_id = reply.message_id
                    state.save()
                    log.info("Recovery: восстановлено сообщение голосования для submission %d", submission.id)
                except TelegramAPIError as e:
                    log.warning("Recovery: не удалось восстановить submission %d: %s", submission.id, e)

    # осиротевшие файлы
    valid = {s.image_path for s in state.pending() if s.image_path}
    storage.cleanup_orphans(valid)


async def shutdown(moderation: ModerationService) -> None:
    """Сохранить состояние и вычистить осиротевшие файлы."""
    state = moderation.state
    state.save()
    valid = {s.image_path for s in state.pending() if s.image_path}
    moderation.storage.cleanup_orphans(valid)
    log.info("Shutdown: состояние сохранено")


async def main(config_path: str = "config.yaml") -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )

    config: Config = load_config(config_path)

    bot = Bot(token=config.token, default=DefaultBotProperties())
    storage = StorageService(config.storage.images_dir)
    state = StateStore(config.storage.state_path)
    state.load()

    publisher = PublishService(bot, config.telegram.publish_chat_id)
    moderation = ModerationService(bot, config, state, storage, publisher)

    # валидация чатов на старте
    for chat_id, label in (
        (config.telegram.source_chat_id, "source_chat_id"),
        (config.telegram.publish_chat_id, "publish_chat_id"),
    ):
        chat = await bot.get_chat(chat_id)
        log.info("%s: %s (id=%s)", label, chat.title, chat.id)

    stats_service = StatsService(bot, config, state)

    dp = Dispatcher()
    dp.include_router(moderation_handlers.setup(config, moderation, stats_service))

    await recover(moderation)

    scheduler_task = asyncio.create_task(deadline_loop(moderation))
    stats_task = None
    if config.stats.interval_hours > 0:
        stats_task = asyncio.create_task(stats_loop(stats_service))

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        log.info("Бот запущен (polling)")
        await dp.start_polling(bot)
    finally:
        scheduler_task.cancel()
        if stats_task:
            stats_task.cancel()
        await shutdown(moderation)
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
