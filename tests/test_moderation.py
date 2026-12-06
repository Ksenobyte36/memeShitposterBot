"""Тесты ModerationService: голосование, кворум, ничья, cooldown, не-админ."""

from datetime import timedelta

import pytest

from bot.models import SubmissionStatus, utcnow
from bot.services.moderation import ModerationService
from bot.services.publisher import PublishService

from tests.conftest import FakeBot, FakeCallback, make_config, make_pending


def build(config, state, storage, bot):
    publisher = PublishService(bot, config.telegram.publish_chat_id)
    return ModerationService(bot, config, state, storage, publisher)


# --- не-админ ---

@pytest.mark.asyncio
async def test_non_admin_vote_ignored(config, state, storage, tmp_path):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    sub = make_pending(state)

    cb = FakeCallback(f"vote:{sub.id}:for", user_id=777)  # не в admins (1,2,3,4)
    counted = await svc.handle_vote(cb)

    assert counted is False
    assert sub.votes == {}
    assert any("не в списке" in a for a in cb.answers)


# --- повторный голос ---

@pytest.mark.asyncio
async def test_repeated_vote_ignored(config, state, storage, tmp_path):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    sub = make_pending(state, votes={1: "for"})

    cb = FakeCallback(f"vote:{sub.id}:against", user_id=1)
    counted = await svc.handle_vote(cb)

    assert counted is False
    assert sub.votes == {1: "for"}


# --- голос не pending ---

@pytest.mark.asyncio
async def test_vote_on_decided_submission_ignored(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    sub = make_pending(state, status="rejected")

    cb = FakeCallback(f"vote:{sub.id}:for", user_id=2)
    counted = await svc.handle_vote(cb)

    assert counted is False
    assert sub.votes == {}


# --- кворум: 3 из 4 за -> approved + публикация ---

@pytest.mark.asyncio
async def test_quorum_majority_for_publishes(config, state, storage, tmp_path):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    sub = make_pending(state, votes={1: "for", 2: "for"})

    cb = FakeCallback(f"vote:{sub.id}:for", user_id=3)  # 3/4 = 75% >= 50%
    await svc.handle_vote(cb)

    assert sub.status == SubmissionStatus.APPROVED
    assert len(bot.sent_photos) == 1
    assert bot.sent_photos[0]["chat_id"] == config.telegram.publish_chat_id


# --- кворум: 3 из 4 против -> rejected ---

@pytest.mark.asyncio
async def test_quorum_majority_against_rejects(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    sub = make_pending(state, votes={1: "against", 2: "against"})

    cb = FakeCallback(f"vote:{sub.id}:against", user_id=3)
    await svc.handle_vote(cb)

    assert sub.status == SubmissionStatus.REJECTED
    assert bot.sent_photos == []


# --- кворум достигнут, но ничья -> решения нет, ждём ---

@pytest.mark.asyncio
async def test_quorum_with_tie_waits(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    sub = make_pending(state, votes={1: "for", 2: "against", 3: "for"})

    cb = FakeCallback(f"vote:{sub.id}:against", user_id=4)  # 4/4 голосов, счёт 2:2
    await svc.handle_vote(cb)

    assert sub.status == SubmissionStatus.PENDING
    assert bot.sent_photos == []


# --- дедлайн: ничья 0:0 -> approved (публикуется) ---

@pytest.mark.asyncio
async def test_deadline_zero_votes_publishes(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    sub = make_pending(state)
    sub.deadline = utcnow() - timedelta(minutes=1)

    await svc.expire_overdue()

    assert sub.status == SubmissionStatus.APPROVED
    assert len(bot.sent_photos) == 1


# --- дедлайн: перевес против -> rejected ---

@pytest.mark.asyncio
async def test_deadline_minority_against_rejects(config, state, storage):
    bot = FakeBot()
    svc = build(config, state, storage, bot)
    sub = make_pending(state, votes={1: "against"})
    sub.deadline = utcnow() - timedelta(minutes=1)

    await svc.expire_overdue()

    assert sub.status == SubmissionStatus.REJECTED
    assert bot.sent_photos == []


# --- публикация упала -> publish_failed ---

@pytest.mark.asyncio
async def test_publish_failure_marks_publish_failed(config, state, storage):
    bot = FakeBot(publish_ok=False)
    svc = build(config, state, storage, bot)
    sub = make_pending(state, votes={1: "for", 2: "for", 3: "for"})
    sub.deadline = utcnow() - timedelta(minutes=1)
    sub.image_path = str(storage.path_for(sub.id))
    storage.path_for(sub.id).write_bytes(b"fake-jpeg")

    await svc.expire_overdue()

    assert sub.status == SubmissionStatus.PUBLISH_FAILED
    assert storage.path_for(sub.id).exists()  # файл не удалён при неудачной публикации
