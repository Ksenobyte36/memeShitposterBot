"""Тесты статистики: счётчики, отчёт с именами, автоотправка по интервалу."""

from datetime import timedelta

import pytest

from bot.models import SubmissionStatus, utcnow
from bot.services.moderation import ModerationService
from bot.services.publisher import PublishService
from bot.services.stats import StatsService

from tests.conftest import FakeBot, FakeCallback, FakeMediaMessage, SimplePhoto, SimpleVideo


def build(config, state, storage, bot):
    publisher = PublishService(bot, config.telegram.publish_chat_id)
    moderation = ModerationService(bot, config, state, storage, publisher)
    stats = StatsService(bot, config, state)
    return moderation, stats


# --- счётчики ---

@pytest.mark.asyncio
async def test_counters_increment_on_events(config, state, storage):
    bot = FakeBot()
    moderation, stats_svc = build(config, state, storage, bot)

    # автор 1 отправляет видео
    msg = FakeMediaMessage(user_id=1, video=SimpleVideo("vid-1"))
    await moderation.handle_media(msg)
    sub = state.pending()[0]

    # 1 голосует и 2 голосует -> кворум 50%, 2:0 -> approved
    await moderation.handle_vote(FakeCallback(f"vote:{sub.id}:for", user_id=1))
    await moderation.handle_vote(FakeCallback(f"vote:{sub.id}:for", user_id=2))

    assert sub.status == SubmissionStatus.APPROVED
    assert state.get_user_stats(1) == {"submitted": 1, "approved": 1, "votes": 1}
    assert state.get_user_stats(2) == {"submitted": 0, "approved": 0, "votes": 1}


@pytest.mark.asyncio
async def test_rejected_submission_not_counted_as_approved(config, state, storage):
    bot = FakeBot()
    moderation, _ = build(config, state, storage, bot)

    msg = FakeMediaMessage(user_id=1, photo=[SimplePhoto("ph-1")])
    await moderation.handle_media(msg)
    sub = state.pending()[0]

    await moderation.handle_vote(FakeCallback(f"vote:{sub.id}:against", user_id=1))
    await moderation.handle_vote(FakeCallback(f"vote:{sub.id}:against", user_id=2))

    assert sub.status == SubmissionStatus.REJECTED
    assert state.get_user_stats(1)["approved"] == 0


# --- отчёт ---

@pytest.mark.asyncio
async def test_report_uses_names_not_ids(config, state, storage):
    bot = FakeBot()
    bot.member_names = {1: "Иван Иванов", 2: "Петр", 3: "Мария", 4: "Олег"}
    _, stats_svc = build(config, state, storage, bot)

    report = await stats_svc.build_report()

    assert "Иван Иванов" in report
    assert "@1" not in report and "👤 1:" not in report
    for name in ("Иван Иванов", "Петр", "Мария", "Олег"):
        assert f"👤 {name}:" in report
    assert "Мемов отправлено:" in report
    assert "Одобрено:" in report
    assert "Проголосовал:" in report


@pytest.mark.asyncio
async def test_report_falls_back_to_id(config, state, storage):
    bot = FakeBot()  # member_names пуст
    _, stats_svc = build(config, state, storage, bot)
    state.record_stat(42, "submitted")

    report = await stats_svc.build_report()

    assert "👤 42:" in report  # нет имени -> id
    assert "Мемов отправлено: 1" in report


# --- автоотправка ---

@pytest.mark.asyncio
async def test_maybe_send_respects_interval(config, state, storage):
    bot = FakeBot()
    _, stats_svc = build(config, state, storage, bot)

    # первого отчёта не было -> отправит
    assert await stats_svc.maybe_send() is True
    assert len(bot.sent_messages) == 1
    assert state.stats_last_sent is not None

    # сразу после — не отправит
    assert await stats_svc.maybe_send() is False
    assert len(bot.sent_messages) == 1

    # через интервал+1 час — отправит
    later = utcnow() + timedelta(hours=config.stats.interval_hours + 1)
    assert await stats_svc.maybe_send(now=later) is True
    assert len(bot.sent_messages) == 2


@pytest.mark.asyncio
async def test_stats_disabled_when_interval_zero(tmp_path, state, storage):
    from tests.conftest import make_config

    config = make_config(tmp_path, stats_interval_hours=0)
    bot = FakeBot()
    _, stats_svc = build(config, state, storage, bot)

    assert await stats_svc.maybe_send() is False
    assert bot.sent_messages == []


# --- persist ---

@pytest.mark.asyncio
async def test_stats_survive_reload(tmp_path, state, storage):
    from bot.services.state import StateStore

    state.record_stat(1, "submitted")
    state.record_stat(1, "votes")
    state.usernames[1] = "Иван"
    state.stats_last_sent = utcnow()
    state.save()

    reloaded = StateStore(state.path)
    reloaded.load()
    assert reloaded.get_user_stats(1) == {"submitted": 1, "approved": 0, "votes": 1}
    assert reloaded.usernames[1] == "Иван"
    assert reloaded.stats_last_sent is not None
