"""Загрузка и валидация конфигурации (config.yaml + .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


class ConfigError(Exception):
    """Ошибка конфигурации."""


@dataclass(frozen=True)
class TelegramConfig:
    source_chat_id: int
    source_topic_id: int
    publish_chat_id: int
    admins: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class ModerationConfig:
    quorum_percent: int = 50
    timeout_minutes: int = 60
    rejected_cooldown_hours: int = 168


@dataclass(frozen=True)
class StatsConfig:
    interval_hours: int = 24  # 0 = отключить автоотчёты


@dataclass(frozen=True)
class StorageConfig:
    images_dir: Path = Path("data/images")
    state_path: Path = Path("data/state.json")


@dataclass(frozen=True)
class Config:
    token: str
    telegram: TelegramConfig
    moderation: ModerationConfig
    stats: StatsConfig
    storage: StorageConfig


def load_config(config_path: str | Path = "config.yaml") -> Config:
    """Загрузить config.yaml и BOT_TOKEN из окружения, проверить корректность."""
    path = Path(config_path)
    if not path.exists():
        raise ConfigError(f"Конфиг не найден: {path} (скопируйте config.example.yaml)")

    with path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise ConfigError("BOT_TOKEN не задан (переменная окружения / .env)")

    tg = raw.get("telegram") or {}
    try:
        telegram = TelegramConfig(
            source_chat_id=int(tg["source_chat_id"]),
            source_topic_id=int(tg["source_topic_id"]),
            publish_chat_id=int(tg["publish_chat_id"]),
            admins=[int(x) for x in tg.get("admins") or []],
        )
    except (KeyError, TypeError, ValueError) as e:
        raise ConfigError(f"Некорректная секция 'telegram': {e}") from e

    if telegram.source_chat_id == 0 or telegram.publish_chat_id == 0:
        raise ConfigError("source_chat_id / publish_chat_id не заполнены")
    if telegram.source_topic_id == 0:
        raise ConfigError("source_topic_id не заполнен")
    if not telegram.admins:
        raise ConfigError("Список admins пуст — некому голосовать")
    if len(set(telegram.admins)) != len(telegram.admins):
        raise ConfigError("В списке admins есть дубликаты")

    mod = raw.get("moderation") or {}
    moderation = ModerationConfig(
        quorum_percent=int(mod.get("quorum_percent", 50)),
        timeout_minutes=int(mod.get("timeout_minutes", 60)),
        rejected_cooldown_hours=int(mod.get("rejected_cooldown_hours", 168)),
    )
    if not 1 <= moderation.quorum_percent <= 100:
        raise ConfigError("quorum_percent должен быть 1..100")
    if moderation.timeout_minutes <= 0:
        raise ConfigError("timeout_minutes должен быть > 0")

    stats_raw = raw.get("stats") or {}
    stats = StatsConfig(interval_hours=int(stats_raw.get("interval_hours", 24)))
    if stats.interval_hours < 0:
        raise ConfigError("stats.interval_hours должен быть >= 0")

    st = raw.get("storage") or {}
    storage = StorageConfig(
        images_dir=Path(st.get("images_dir", "data/images")),
        state_path=Path(st.get("state_path", "data/state.json")),
    )

    return Config(
        token=token,
        telegram=telegram,
        moderation=moderation,
        stats=stats,
        storage=storage,
    )
