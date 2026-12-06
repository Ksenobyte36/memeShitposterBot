"""StateStore: состояние бота в JSON-файле с атомарной записью."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator, Optional

from bot.models import Submission, SubmissionStatus, utcnow

log = logging.getLogger(__name__)

STATE_VERSION = 1
STAT_FIELDS = ("submitted", "approved", "votes")


class StateStore:
    """Хранит submissions в памяти, персистит в data/state.json.

    Запись атомарная: state.json.tmp -> os.replace().
    Битый файл при загрузке сохраняется как state.json.broken, состояние начинается заново.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.submissions: dict[int, Submission] = {}
        self.next_id: int = 1
        self.stats: dict[int, dict[str, int]] = {}  # user_id -> {submitted, approved, votes}
        self.usernames: dict[int, str] = {}  # user_id -> имя (кэш)
        self.stats_last_sent: Optional[datetime] = None

    # --- загрузка / сохранение ---

    def load(self) -> None:
        if not self.path.exists():
            log.info("state.json не найден — стартуем с пустым состоянием")
            return
        try:
            with self.path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            self.next_id = int(data.get("next_id", 1))
            self.submissions = {
                int(k): Submission.from_dict(v)
                for k, v in (data.get("submissions") or {}).items()
            }
            self.stats = {
                int(uid): {f: int(vals.get(f, 0)) for f in STAT_FIELDS}
                for uid, vals in (data.get("user_stats") or {}).items()
            }
            self.usernames = {int(uid): str(name) for uid, name in (data.get("usernames") or {}).items()}
            last_sent = data.get("stats_last_sent")
            self.stats_last_sent = datetime.fromisoformat(last_sent) if last_sent else None
            log.info("Состояние загружено: %d записей", len(self.submissions))
        except Exception as e:  # noqa: BLE001
            broken = self.path.with_suffix(".json.broken")
            try:
                os.replace(self.path, broken)
            except OSError:
                pass
            log.critical("state.json повреждён (%s), копия: %s — стартуем заново", e, broken)
            self.submissions = {}
            self.next_id = 1

    def save(self, prune_before: Optional[timedelta] = None) -> None:
        """Атомарно записать состояние на диск."""
        if prune_before is not None:
            self._prune(prune_before)
        data = {
            "version": STATE_VERSION,
            "next_id": self.next_id,
            "submissions": {str(k): v.to_dict() for k, v in self.submissions.items()},
            "user_stats": {str(uid): vals for uid, vals in self.stats.items()},
            "usernames": {str(uid): name for uid, name in self.usernames.items()},
            "stats_last_sent": self.stats_last_sent.isoformat() if self.stats_last_sent else None,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)
        log.debug("Состояние сохранено: %d записей, %d статистик", len(self.submissions), len(self.stats))

    def _prune(self, older_than: timedelta) -> None:
        """Удалить решённые записи старше заданного возраста."""
        cutoff = utcnow() - older_than
        removed = 0
        for sid in list(self.submissions):
            sub = self.submissions[sid]
            if sub.status in (SubmissionStatus.EXPIRED, SubmissionStatus.REJECTED):
                if sub.created_at < cutoff:
                    del self.submissions[sid]
                    removed += 1
        if removed:
            log.info("Prune: удалено устаревших записей: %d", removed)

    # --- доступ ---

    def add(self, submission: Submission) -> Submission:
        submission.id = self.next_id
        self.next_id += 1
        self.submissions[submission.id] = submission
        return submission

    def get(self, submission_id: int) -> Optional[Submission]:
        return self.submissions.get(submission_id)

    def pending(self) -> list[Submission]:
        return [s for s in self.submissions.values() if s.status == SubmissionStatus.PENDING]

    def iter_all(self) -> Iterator[Submission]:
        return iter(self.submissions.values())

    # --- накопительная статистика ---

    def record_stat(self, user_id: Optional[int], field: str) -> None:
        """Инкремент счётчика статистики (submitted / approved / votes)."""
        if user_id is None or field not in STAT_FIELDS:
            return
        entry = self.stats.setdefault(user_id, {f: 0 for f in STAT_FIELDS})
        entry[field] += 1

    def get_user_stats(self, user_id: int) -> dict[str, int]:
        return dict(self.stats.get(user_id) or {f: 0 for f in STAT_FIELDS})

    def all_stat_user_ids(self) -> set[int]:
        return set(self.stats)

    def rejected_hashes(self, cooldown: timedelta) -> set[str]:
        """Хэши отклонённых мемов, актуальных в рамках cooldown."""
        if cooldown <= timedelta(0):
            return set()
        cutoff = utcnow() - cooldown
        return {
            s.image_hash
            for s in self.submissions.values()
            if s.status == SubmissionStatus.REJECTED and s.image_hash and s.created_at >= cutoff
        }
