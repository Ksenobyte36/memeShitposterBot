"""Тесты cooldown: повторный отклонённый мем отклоняется по хэшу."""

from datetime import timedelta

import pytest

from bot.services.state import StateStore

from tests.conftest import make_pending


def test_rejected_hash_detected_within_cooldown(tmp_path):
    state = StateStore(tmp_path / "state.json")
    state.load()
    make_pending(state, status="rejected", image_hash="hash123")

    assert "hash123" in state.rejected_hashes(timedelta(hours=168))
    assert "hash123" not in state.rejected_hashes(timedelta(hours=0))
