"""Фоновая проверка истёкших дедлайнов."""

from __future__ import annotations

import asyncio
import logging

from bot.services.moderation import ModerationService
from bot.services.stats import StatsService

log = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 60
STATS_CHECK_SECONDS = 300


async def deadline_loop(moderation: ModerationService, interval: int = CHECK_INTERVAL_SECONDS) -> None:
    log.info("Scheduler запущен (интервал %d сек)", interval)
    while True:
        try:
            await moderation.expire_overdue()
        except Exception:  # noqa: BLE001
            log.exception("Ошибка проверки дедлайнов")
        await asyncio.sleep(interval)


async def stats_loop(stats: StatsService, interval: int = STATS_CHECK_SECONDS) -> None:
    """Периодическая проверка: пора ли слать Суточный отчёт (интервал в конфиге)."""
    log.info("Stats loop запущен (проверка каждые %d сек)", interval)
    while True:
        try:
            if await stats.maybe_send():
                log.info("Автоотчёт статистики отправлен")
        except Exception:  # noqa: BLE001
            log.exception("Ошибка отправки статистики")
        await asyncio.sleep(interval)
