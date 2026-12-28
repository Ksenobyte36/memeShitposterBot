"""Тесты гифок/анимаций: приём, хранение, публикация через send_animation."""

from pathlib import Path

import pytest

from bot.models import SubmissionStatus
from bot.services.moderation import ModerationService
from bot.services.publisher import PublishService

from tests.conftest import (
    FakeBot,
    FakeCallback,
    FakeMediaMessage,
    SimpleAnimation,
)


def build(config, state, storage, bot):
    publisher = PublishService(bot, config.telegram.publish_chat_id)
    return ModerationService(bot, config, state, storage, publisher)


@pytest.mark.asyncio
async def test_animation_submission_created(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    msg = FakeMediaMessage(animation=SimpleAnimation("anim-file-1"))

    await svc.handle_media(msg)

    pending = state.pending()
    assert len(pending) == 1
    sub = pending[0]
    assert sub.media_type == "animation"
    assert sub.file_id == "anim-file-1"
    assert sub.image_path.endswith(".mp4")


@pytest.mark.asyncio
async def test_animation_publish_uses_send_animation(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    msg = FakeMediaMessage(animation=SimpleAnimation("anim-file-2"))
    await svc.handle_media(msg)
    sub = state.pending()[0]

    cb = FakeCallback(f"vote:{sub.id}:for", user_id=1)
    cb2 = FakeCallback(f"vote:{sub.id}:for", user_id=2)
    await svc.handle_vote(cb)
    await svc.handle_vote(cb2)  # 2/4 = 50% кворум, перекос за

    assert sub.status == SubmissionStatus.APPROVED
    assert len(bot.sent_photos) == 1
    assert bot.sent_photos[0]["kind"] == "animation"
    assert bot.sent_photos[0]["photo"] == "anim-file-2"


@pytest.mark.asyncio
async def test_duplicate_animation_blocked_by_cooldown(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)

    msg = FakeMediaMessage(animation=SimpleAnimation("anim-file-3"))
    await svc.handle_media(msg)
    sub = state.pending()[0]

    # отклоняем
    cb = FakeCallback(f"vote:{sub.id}:against", user_id=1)
    cb2 = FakeCallback(f"vote:{sub.id}:against", user_id=2)
    await svc.handle_vote(cb)
    await svc.handle_vote(cb2)
    assert sub.status == SubmissionStatus.REJECTED

    # тот же файл снова — cooldown
    msg2 = FakeMediaMessage(message_id=77, animation=SimpleAnimation("anim-file-3"))
    sent_before = len(bot.sent_messages)
    await svc.handle_media(msg2)

    assert state.pending() == []
    # ответ "уже отклонён"
    assert any("уже отклонён" in m["text"] for m in bot.sent_messages[sent_before:])


@pytest.mark.asyncio
async def test_animation_rejection_removes_file(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    msg = FakeMediaMessage(animation=SimpleAnimation("anim-file-4"))
    await svc.handle_media(msg)
    sub = state.pending()[0]
    image_path = sub.image_path

    cb = FakeCallback(f"vote:{sub.id}:against", user_id=1)
    cb2 = FakeCallback(f"vote:{sub.id}:against", user_id=2)
    await svc.handle_vote(cb)
    await svc.handle_vote(cb2)

    assert sub.status == SubmissionStatus.REJECTED
    assert not Path(image_path).exists()
