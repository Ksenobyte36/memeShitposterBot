"""Общие фикстуры и фейки для тестов."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import pytest

from bot.config import Config, ModerationConfig, StorageConfig, TelegramConfig
from bot.models import Submission
from bot.services.state import StateStore
from bot.services.storage import StorageService


def make_config(tmp_path: Path, admins=(1, 2, 3, 4), timeout_minutes=60, quorum_percent=50, cooldown_hours=168, stats_interval_hours=24) -> Config:
    from bot.config import StatsConfig

    return Config(
        token="fake-token",
        telegram=TelegramConfig(
            source_chat_id=-1001,
            source_topic_id=42,
            publish_chat_id=-1002,
            admins=list(admins),
        ),
        moderation=ModerationConfig(
            quorum_percent=quorum_percent,
            timeout_minutes=timeout_minutes,
            rejected_cooldown_hours=cooldown_hours,
        ),
        stats=StatsConfig(interval_hours=stats_interval_hours),
        storage=StorageConfig(
            images_dir=tmp_path / "images",
            state_path=tmp_path / "state.json",
        ),
    )


@pytest.fixture
def config(tmp_path) -> Config:
    return make_config(tmp_path)


@pytest.fixture
def state(tmp_path) -> StateStore:
    s = StateStore(tmp_path / "state.json")
    s.load()
    return s


@pytest.fixture
def storage(tmp_path) -> StorageService:
    return StorageService(tmp_path / "images")


class FakeMessage:
    def __init__(self, message_id: int = 1, user_id: Optional[int] = None, text: str = ""):
        self.message_id = message_id
        self.from_user = SimpleUser(user_id) if user_id is not None else None
        self.text = text


class SimpleUser:
    def __init__(self, id: int):
        self.id = id


class FakeBot:
    """Фейковый aiogram Bot: записывает вызовы."""

    def __init__(self, publish_ok: bool = True):
        self.sent_messages: list[dict[str, Any]] = []
        self.sent_photos: list[dict[str, Any]] = []
        self.edited: list[dict[str, Any]] = []
        self.next_message_id = 100
        self.publish_ok = publish_ok
        self.member_names: dict[int, str] = {}

    async def send_message(self, chat_id, text, reply_to_message_id=None, reply_markup=None):
        self.next_message_id += 1
        self.sent_messages.append({"chat_id": chat_id, "text": text, "markup": reply_markup})
        return SimpleMessage(self.next_message_id)

    async def send_photo(self, chat_id, photo, caption=None):
        if not self.publish_ok:
            from aiogram.exceptions import TelegramAPIError

            raise TelegramAPIError(method="sendPhoto", message="fail")
        self.next_message_id += 1
        self.sent_photos.append({"chat_id": chat_id, "photo": photo})
        return SimpleMessage(self.next_message_id)

    async def send_video(self, chat_id, video, caption=None):
        if not self.publish_ok:
            from aiogram.exceptions import TelegramAPIError

            raise TelegramAPIError(method="sendVideo", message="fail")
        self.next_message_id += 1
        self.sent_photos.append({"chat_id": chat_id, "photo": video, "kind": "video"})
        return SimpleMessage(self.next_message_id)

    async def send_animation(self, chat_id, animation, caption=None):
        if not self.publish_ok:
            from aiogram.exceptions import TelegramAPIError

            raise TelegramAPIError(method="sendAnimation", message="fail")
        self.next_message_id += 1
        self.sent_photos.append({"chat_id": chat_id, "photo": animation, "kind": "animation"})
        return SimpleMessage(self.next_message_id)

    async def get_file(self, file_id):
        return SimpleFile(f"videos/{file_id}.mp4")

    async def get_chat_member(self, chat_id, user_id):
        return SimpleMember(self.member_names.get(user_id))

    async def download(self, file_id, destination):
        # пишем фиктивные байты — хэш будет считаться от них
        with open(destination, "wb") as f:
            f.write(b"fake-media-bytes")

    async def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        self.edited.append({"chat_id": chat_id, "message_id": message_id, "text": text, "markup": reply_markup})


class SimpleMessage:
    def __init__(self, message_id: int):
        self.message_id = message_id


class SimpleFile:
    def __init__(self, file_path: str):
        self.file_path = file_path


class SimpleMember:
    def __init__(self, full_name: str | None):
        self.user = SimpleUserWithFull(full_name)


class SimpleUserWithFull:
    def __init__(self, full_name: str | None):
        self.full_name = full_name
        self.username = None


class SimplePhoto:
    def __init__(self, file_id: str):
        self.file_id = file_id


class SimpleVideo:
    def __init__(self, file_id: str):
        self.file_id = file_id


class SimpleAnimation:
    def __init__(self, file_id: str):
        self.file_id = file_id


class FakeMediaMessage:
    """Сообщение с фото, видео или гифкой для handle_media."""

    def __init__(self, message_id=1, user_id=999, chat_id=-1001, thread_id=42, photo=None, video=None, animation=None, caption=None):
        self.message_id = message_id
        self.from_user = SimpleUser(user_id)
        self.photo = photo
        self.video = video
        self.animation = animation
        self.caption = caption

        class Chat:
            id = chat_id

        self.chat = Chat()
        self.message_thread_id = thread_id


class FakeCallback:
    def __init__(self, data: str, user_id: int):
        self.data = data
        self.from_user = SimpleUser(user_id)
        self.answers: list[str] = []
        self.message = SimpleMessageWithChat(500, -1001)

    async def answer(self, text: Optional[str] = None, show_alert: bool = False):
        self.answers.append(text or "")


class SimpleMessageWithChat:
    def __init__(self, message_id: int, chat_id: int):
        self.message_id = message_id

        class Chat:
            id = chat_id

        self.chat = Chat()


def make_pending(state: StateStore, status="pending", votes=None, image_hash="abc", **kwargs) -> Submission:
    from bot.models import SubmissionStatus, utcnow
    from datetime import timedelta

    sub = Submission(
        id=0,
        message_id=kwargs.pop("message_id", 10),
        topic_id=42,
        file_id="file123",
        image_path="",
        caption=None,
        image_hash=image_hash,
        status=SubmissionStatus(status),
        votes=votes or {},
        created_at=utcnow(),
        deadline=utcnow() + timedelta(minutes=60),
        author_id=999,
    )
    state.add(sub)
    return sub
