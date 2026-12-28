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
        """Опубликовать медиа (фото или видео). True при успехе."""
        log.debug("Публикация submission #%d (%s) в чат %s", submission.id, submission.media_type, self._chat_id)
        try:
            if submission.media_type == "video":
                await self._bot.send_video(self._chat_id, submission.file_id)
            elif submission.media_type == "animation":
                await self._bot.send_animation(self._chat_id, submission.file_id)
            else:
                await self._bot.send_photo(self._chat_id, submission.file_id)
            log.info("Submission %d (%s) опубликован", submission.id, submission.media_type)
            return True
        except TelegramAPIError as e:
            log.error("Публикация submission %d не удалась: %s", submission.id, e)
            return False
