"""Тесты видео: приём, хранение, публикация через send_video."""

import pytest

from bot.models import SubmissionStatus
from bot.services.moderation import ModerationService
from bot.services.publisher import PublishService

from tests.conftest import (
    FakeBot,
    FakeCallback,
    FakeMediaMessage,
    SimplePhoto,
    SimpleVideo,
)


def build(config, state, storage, bot):
    publisher = PublishService(bot, config.telegram.publish_chat_id)
    return ModerationService(bot, config, state, storage, publisher)


@pytest.mark.asyncio
async def test_video_submission_created(config, state, storage, tmp_path):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    msg = FakeMediaMessage(video=SimpleVideo("video-file-1"))

    await svc.handle_media(msg)

    pending = state.pending()
    assert len(pending) == 1
    sub = pending[0]
    assert sub.media_type == "video"
    assert sub.file_id == "video-file-1"
    assert sub.image_path.endswith(".mp4")


@pytest.mark.asyncio
async def test_photo_submission_still_photo(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    msg = FakeMediaMessage(photo=[SimplePhoto("small"), SimplePhoto("big")])

    await svc.handle_media(msg)

    sub = state.pending()[0]
    assert sub.media_type == "photo"
    assert sub.file_id == "big"  # наибольшее разрешение
    assert sub.image_path.endswith(".jpg")


@pytest.mark.asyncio
async def test_video_publish_uses_send_video(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    msg = FakeMediaMessage(video=SimpleVideo("video-file-2"))
    await svc.handle_media(msg)
    sub = state.pending()[0]

    cb = FakeCallback(f"vote:{sub.id}:for", user_id=1)
    cb2 = FakeCallback(f"vote:{sub.id}:for", user_id=2)
    await svc.handle_vote(cb)
    await svc.handle_vote(cb2)  # 2/4 = 50% кворум, перекос за

    assert sub.status == SubmissionStatus.APPROVED
    assert len(bot.sent_photos) == 1
    assert bot.sent_photos[0]["kind"] == "video"
    assert bot.sent_photos[0]["photo"] == "video-file-2"


@pytest.mark.asyncio
async def test_duplicate_video_blocked_by_cooldown(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)

    msg = FakeMediaMessage(video=SimpleVideo("video-file-3"))
    await svc.handle_media(msg)
    sub = state.pending()[0]

    # отклоняем
    cb = FakeCallback(f"vote:{sub.id}:against", user_id=1)
    cb2 = FakeCallback(f"vote:{sub.id}:against", user_id=2)
    await svc.handle_vote(cb)
    await svc.handle_vote(cb2)
    assert sub.status == SubmissionStatus.REJECTED

    # тот же файл снова — cooldown
    msg2 = FakeMediaMessage(message_id=77, video=SimpleVideo("video-file-3"))
    sent_before = len(bot.sent_messages)
    await svc.handle_media(msg2)

    assert state.pending() == []
    # ответ "уже отклонён"
    assert any("уже отклонён" in m["text"] for m in bot.sent_messages[sent_before:])
