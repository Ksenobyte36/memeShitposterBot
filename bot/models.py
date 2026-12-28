"""Модели данных и сериализация состояния."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional


class SubmissionStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    PUBLISH_FAILED = "publish_failed"


VOTE_FOR = "for"
VOTE_AGAINST = "against"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Submission:
    id: int
    message_id: int
    topic_id: Optional[int]
    file_id: str
    image_path: str
    caption: Optional[str]
    image_hash: str
    status: SubmissionStatus
    votes: dict[int, str]  # user_id -> "for" | "against"
    created_at: datetime
    deadline: datetime
    author_id: Optional[int] = None
    reply_message_id: Optional[int] = None
    media_type: str = "photo"  # "photo" | "video" | "animation"

    # --- подсчёт голосов ---

    @property
    def votes_for(self) -> int:
        return sum(1 for v in self.votes.values() if v == VOTE_FOR)

    @property
    def votes_against(self) -> int:
        return sum(1 for v in self.votes.values() if v == VOTE_AGAINST)

    # --- сериализация ---

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "message_id": self.message_id,
            "topic_id": self.topic_id,
            "file_id": self.file_id,
            "media_type": self.media_type,
            "image_path": self.image_path,
            "caption": self.caption,
            "image_hash": self.image_hash,
            "status": self.status.value,
            "votes": {str(uid): vote for uid, vote in self.votes.items()},
            "created_at": self.created_at.isoformat(),
            "deadline": self.deadline.isoformat(),
            "author_id": self.author_id,
            "reply_message_id": self.reply_message_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Submission":
        return cls(
            id=int(data["id"]),
            message_id=int(data["message_id"]),
            topic_id=data.get("topic_id"),
            file_id=str(data["file_id"]),
            media_type=str(data.get("media_type", "photo")),
            image_path=str(data["image_path"]),
            caption=data.get("caption"),
            image_hash=str(data.get("image_hash", "")),
            status=SubmissionStatus(data["status"]),
            votes={int(k): str(v) for k, v in (data.get("votes") or {}).items()},
            created_at=datetime.fromisoformat(data["created_at"]),
            deadline=datetime.fromisoformat(data["deadline"]),
            author_id=data.get("author_id"),
            reply_message_id=data.get("reply_message_id"),
        )
