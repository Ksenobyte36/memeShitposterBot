"""Статистика модерации: накопительные счётчики, отчёты в админ-чат, /stats."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Optional

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot.config import Config
from bot.models import utcnow
from bot.services.state import StateStore

log = logging.getLogger(__name__)


class StatsService:
    def __init__(self, bot: Bot, config: Config, state: StateStore) -> None:
        self._bot = bot
        self._cfg = config
        self._state = state

    # --- отчёты ---

    async def build_report(self) -> str:
        admins = self._cfg.telegram.admins
        stat_ids = self._state.all_stat_user_ids()
        # сначала админы (в порядке конфига), затем остальные, у кого есть активность
        user_ids = list(admins) + sorted(stat_ids - set(admins))
        names = await self._resolve_names(user_ids)

        lines = ["📊 Статистика модерации", ""]
        for uid in user_ids:
            stats = self._state.get_user_stats(uid)
            lines.append(f"👤 {names.get(uid, str(uid))}:")
            lines.append(f"  • Мемов отправлено: {stats['submitted']}")
            lines.append(f"  • Одобрено: {stats['approved']}")
            lines.append(f"  • Проголосовал: {stats['votes']} раз")
            lines.append("")
        return "\n".join(lines).rstrip()

    async def send_report(self, mark_sent: bool = True) -> str:
        """Отправить отчёт в админ-чат. mark_sent — сбросить таймер автоотчёта."""
        text = await self.build_report()
        log.info("Отправка отчёта статистики в чат %s", self._cfg.telegram.source_chat_id)
        await self._bot.send_message(chat_id=self._cfg.telegram.source_chat_id, text=text)
        if mark_sent:
            self._state.stats_last_sent = utcnow()
            self._state.save()
        return text

    async def maybe_send(self, now: Optional[datetime] = None) -> bool:
        """Отправить автоотчёт, если прошёл интервал из конфига. True — если отправлен."""
        interval_hours = self._cfg.stats.interval_hours
        if interval_hours <= 0:
            return False
        now = now or utcnow()
        last = self._state.stats_last_sent
        if last is not None and now - last < timedelta(hours=interval_hours):
            return False
        await self.send_report()
        return True

    # --- имена админов ---

    async def _resolve_names(self, user_ids: list[int]) -> dict[int, str]:
        """Имена участников с кэшированием в state; fallback — id."""
        names: dict[int, str] = {}
        for uid in user_ids:
            if uid in self._state.usernames:
                names[uid] = self._state.usernames[uid]
                continue
            try:
                member = await self._bot.get_chat_member(self._cfg.telegram.source_chat_id, uid)
                user = member.user
                name = user.full_name
                if not name and user.username:
                    name = f"@{user.username}"
                if not name:
                    name = str(uid)
                self._state.usernames[uid] = name
                names[uid] = name
            except TelegramAPIError as e:
                log.warning("Не удалось получить имя пользователя %s: %s", uid, e)
                names[uid] = str(uid)
        self._state.save()
        return names
