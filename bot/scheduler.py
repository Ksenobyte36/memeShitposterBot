"""Фоновая проверка истёкших дедлайнов."""

from __future__ import annotations

import asyncio
import logging

from bot.services.moderation import ModerationService

log = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 60


async def deadline_loop(moderation: ModerationService, interval: int = CHECK_INTERVAL_SECONDS) -> None:
    log.info("Scheduler запущен (интервал %d сек)", interval)
    while True:
        try:
            await moderation.expire_overdue()
        except Exception:  # noqa: BLE001
            log.exception("Ошибка проверки дедлайнов")
        await asyncio.sleep(interval)
