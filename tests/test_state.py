"""Тесты StateStore: загрузка, битый файл, cooldown-хэши, атомарная запись."""

import json
from datetime import timedelta
from pathlib import Path

from bot.models import SubmissionStatus, utcnow
from bot.services.state import StateStore

from tests.conftest import make_pending


def test_save_and_load_roundtrip(tmp_path: Path):
    path = tmp_path / "state.json"
    s1 = StateStore(path)
    s1.load()
    make_pending(s1, votes={1: "for", 2: "against"}, image_hash="deadbeef")
    s1.save()

    s2 = StateStore(path)
    s2.load()
    sub = s2.get(1)
    assert sub is not None
    assert sub.votes == {1: "for", 2: "against"}
    assert sub.image_hash == "deadbeef"
    assert s2.next_id == 2


def test_broken_state_starts_fresh(tmp_path: Path):
    path = tmp_path / "state.json"
    path.write_text("{not valid json", encoding="utf-8")

    s = StateStore(path)
    s.load()

    assert s.submissions == {}
    assert (tmp_path / "state.json.broken").exists()
    assert not path.exists()  # перемещён в .broken


def test_rejected_hashes_respects_cooldown(tmp_path: Path):
    s = StateStore(tmp_path / "state.json")
    s.load()
    make_pending(s, status="rejected", image_hash="old")
    old = list(s.submissions.values())[0]
    from datetime import timedelta

    old.created_at = utcnow() - timedelta(days=30)
    make_pending(s, status="rejected", image_hash="new")

    cooldown = timedelta(hours=168)
    assert s.rejected_hashes(cooldown) == {"new"}
    assert s.rejected_hashes(timedelta(0)) == set()


def test_prune_removes_old_rejected(tmp_path: Path):
    s = StateStore(tmp_path / "state.json")
    s.load()
    make_pending(s, status="rejected", image_hash="old")
    list(s.submissions.values())[0].created_at = utcnow() - timedelta(days=30)
    make_pending(s, status="pending", image_hash="live")

    s.save(prune_before=timedelta(hours=168))

    assert len(s.submissions) == 1
    assert list(s.submissions.values())[0].status == SubmissionStatus.PENDING


def test_save_is_atomic_no_tmp_left(tmp_path: Path):
    s = StateStore(tmp_path / "state.json")
    s.load()
    s.save()
    data = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert not (tmp_path / "state.json.tmp").exists()
