"""Публикация одобренных мемов в целевой чат."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot.models import Submission

log = logging.getLogger(__name__)


class PublishService:
    def __init__(self, bot: Bot, publish_chat_id: int) -> None:
        self._bot = bot
        self._chat_id = publish_chat_id

    async def publish(self, submission: Submission) -> bool:
        """Опубликовать изображение. True при успехе."""
        try:
            await self._bot.send_photo(self._chat_id, submission.file_id)
            log.info("Submission %d опубликован", submission.id)
            return True
        except TelegramAPIError as e:
            log.error("Публикация submission %d не удалась: %s", submission.id, e)
            return False
