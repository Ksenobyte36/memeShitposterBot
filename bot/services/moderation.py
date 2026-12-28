"""Логика модерации: приём мемов, голосование, решения, дедлайны."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import timedelta
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message

from bot.config import Config
from bot.keyboards import empty_keyboard, vote_keyboard
from bot.models import VOTE_AGAINST, VOTE_FOR, Submission, SubmissionStatus, utcnow
from bot.services.publisher import PublishService
from bot.services.state import StateStore
from bot.services.storage import StorageService

log = logging.getLogger(__name__)

VOTE_PREFIX = "vote"


class ModerationService:
    def __init__(
        self,
        bot: Bot,
        config: Config,
        state: StateStore,
        storage: StorageService,
        publisher: PublishService,
    ) -> None:
        self._bot = bot
        self._cfg = config
        self._state = state
        self._storage = storage
        self._publisher = publisher
        self._cooldown = timedelta(hours=config.moderation.rejected_cooldown_hours)

    # --- 5.1 приём медиа (фото / видео / гифки-анимации) ---

    async def handle_media(self, message: Message) -> None:
        photo = getattr(message, "photo", None)
        video = getattr(message, "video", None)
        animation = getattr(message, "animation", None)
        if photo:
            file_id = photo[-1].file_id  # наибольшее разрешение в конце списка
            ext = "jpg"
            media_type = "photo"
        elif video:
            file_id = video.file_id
            media_type = "video"
            ext = await self._guess_ext(file_id, "mp4")
        elif animation:
            file_id = animation.file_id
            media_type = "animation"
            # Telegram отдаёт анимации как .mp4, но старые gif могут прийти .gif
            ext = await self._guess_ext(file_id, "mp4")
        else:
            return
        author_id = message.from_user.id if message.from_user else None

        # скачиваем во временный файл и считаем хэш
        tmp_path = self._storage.images_dir / f"tmp_{uuid.uuid4().hex}.{ext}"
        try:
            await self._bot.download(file_id, str(tmp_path))
            image_hash = self._sha256(tmp_path)
        except (TelegramAPIError, OSError) as e:
            log.error("Не удалось скачать фото (msg %s): %s", message.message_id, e)
            self._storage.delete(tmp_path)
            await self._safe_reply(message, "⚠️ Не удалось скачать изображение")
            return

        log.debug(
            "Скачано медиа msg=%s: hash=%s…, временный файл %s",
            message.message_id,
            image_hash[:8],
            tmp_path.name,
        )

        # cooldown: уже отклонённый мем
        if image_hash in self._state.rejected_hashes(self._cooldown):
            log.info("Мем отклонён cooldown-ом (hash %s…, автор msg=%s)", image_hash[:8], author_id)
            self._storage.delete(tmp_path)
            await self._safe_reply(message, "❌ Этот мем уже отклонён")
            return

        submission = Submission(
            id=0,  # назначит StateStore.add
            message_id=message.message_id,
            topic_id=message.message_thread_id,
            file_id=file_id,
            image_path="",
            caption=message.caption,
            image_hash=image_hash,
            status=SubmissionStatus.PENDING,
            media_type=media_type,
            votes={},
            created_at=utcnow(),
            deadline=utcnow() + timedelta(minutes=self._cfg.moderation.timeout_minutes),
            author_id=author_id,
        )
        self._state.add(submission)
        self._state.record_stat(author_id, "submitted")
        image_path = self._storage.path_for(submission.id, ext)
        tmp_path.replace(image_path)
        submission.image_path = str(image_path)
        self._save()

        reply = await self._bot.send_message(
            chat_id=message.chat.id,
            text=self.pending_text(submission),
            reply_to_message_id=message.message_id,
            reply_markup=vote_keyboard(submission.id),
        )
        submission.reply_message_id = reply.message_id
        self._save()
        log.info(
            "Мем #%d принят: тип=%s, автор=%s, msg=%s, файл=%s, дедлайн=%s UTC",
            submission.id,
            media_type,
            author_id,
            message.message_id,
            image_path.name,
            submission.deadline.strftime("%Y-%m-%d %H:%M"),
        )

    # --- 5.2 голосование ---

    async def handle_vote(self, callback: CallbackQuery) -> bool:
        """Обработать callback. Возвращает True, если голос учтён."""
        try:
            _, raw_id, vote = callback.data.split(":")
            submission_id = int(raw_id)
        except (ValueError, AttributeError):
            log.warning("Некорректный callback_data: %r", callback.data)
            await callback.answer("Некорректная команда")
            return False

        if vote not in (VOTE_FOR, VOTE_AGAINST):
            log.warning("Некорректное значение голоса: %r (callback %r)", vote, callback.data)
            await callback.answer("Некорректный голос")
            return False

        user_id = callback.from_user.id if callback.from_user else None
        if user_id not in self._cfg.telegram.admins:
            log.info("Голос отклонён: user=%s не в списке модераторов (submission #%d)", user_id, submission_id)
            await callback.answer("⛔ Вы не в списке модераторов", show_alert=False)
            return False

        submission = self._state.get(submission_id)
        if submission is None or submission.status != SubmissionStatus.PENDING:
            status_name = submission.status.value if submission else "нет записи"
            log.debug("Голос отклонён: submission #%d не в статусе pending (%s)", submission_id, status_name)
            await callback.answer("Голосование уже завершено")
            return False

        if user_id in submission.votes:
            log.debug("Голос отклонён: user=%s уже голосовал (submission #%d)", user_id, submission_id)
            await callback.answer("Ваш голос уже учтён")
            return False

        submission.votes[user_id] = vote
        self._state.record_stat(user_id, "votes")
        self._save()
        log.info(
            "Голос учтён: user=%s → %s (submission #%d, счёт %d:%d, всего голосов %d/%d)",
            user_id,
            "за" if vote == VOTE_FOR else "против",
            submission.id,
            submission.votes_for,
            submission.votes_against,
            len(submission.votes),
            len(self._cfg.telegram.admins),
        )

        # кворум и решение (ничья решения не даёт — ждём перекоса или дедлайна)
        if self._quorum_reached(submission):
            log.info("Кворум достигнут для submission #%d (%d:%d)", submission.id, submission.votes_for, submission.votes_against)
            if submission.votes_for > submission.votes_against:
                await self._decide(submission, SubmissionStatus.APPROVED)
            elif submission.votes_against > submission.votes_for:
                await self._decide(submission, SubmissionStatus.REJECTED)

        if submission.status == SubmissionStatus.PENDING:
            await self._edit_vote_message(submission)
        await callback.answer()
        return True

    # --- 5.3 решения ---

    async def expire_overdue(self) -> None:
        """Проверить pending-записи с истёкшим дедлайном."""
        now = utcnow()
        for submission in self._state.pending():
            if submission.deadline <= now:
                await self._expire(submission)

    async def _expire(self, submission: Submission) -> None:
        log.info(
            "Дедлайн истёк: submission #%d (счёт %d:%d)",
            submission.id,
            submission.votes_for,
            submission.votes_against,
        )
        # ничья (включая 0:0) — в пользу "Смешно"
        if submission.votes_for >= submission.votes_against:
            await self._decide(submission, SubmissionStatus.APPROVED, expired=True)
        else:
            await self._decide(submission, SubmissionStatus.REJECTED, expired=True)

    async def _decide(
        self, submission: Submission, status: SubmissionStatus, expired: bool = False
    ) -> None:
        submission.status = status
        self._save()

        log.info(
            "Решение по submission #%d: %s (голоса %d:%d, автор=%s)",
            submission.id,
            status.value,
            submission.votes_for,
            submission.votes_against,
            submission.author_id,
        )

        if status == SubmissionStatus.APPROVED:
            published = await self._publisher.publish(submission)
            if published:
                self._state.record_stat(submission.author_id, "approved")
                log.debug("Submission #%d: файл %s удалён", submission.id, Path(submission.image_path).name if submission.image_path else "—")
                self._storage.delete(submission.image_path)
                submission.image_path = ""
                text = "✅ Одобрено и опубликовано"
                if expired:
                    text = "✅ Одобрено по истечении времени и опубликовано"
            else:
                submission.status = SubmissionStatus.PUBLISH_FAILED
                text = "⚠️ Одобрено, но публикация не удалась — сообщите админу"
        elif status == SubmissionStatus.REJECTED:
            self._storage.delete(submission.image_path)
            submission.image_path = ""
            text = "⏰ Время истекло — мем не опубликован" if expired else "❌ Отклонено"
        else:
            log.error("_decide вызван с неожиданным статусом: %s", status)
            return

        self._save()
        await self._edit_vote_message(submission, text)

    # --- вспомогательное ---

    @property
    def bot(self) -> Bot:
        return self._bot

    @property
    def state(self) -> StateStore:
        return self._state

    @property
    def storage(self) -> StorageService:
        return self._storage

    @property
    def config(self) -> Config:
        return self._cfg

    async def expire_one(self, submission: Submission) -> None:
        """Применить решение по истёкшей записи (используется в recovery)."""
        await self._expire(submission)

    def _quorum_reached(self, submission: Submission) -> bool:
        total_admins = len(self._cfg.telegram.admins)
        voted = len(submission.votes)
        return total_admins > 0 and voted / total_admins * 100 >= self._cfg.moderation.quorum_percent

    async def _guess_ext(self, file_id: str, default: str) -> str:
        """Расширение видео по file_path из Telegram (fallback — default)."""
        try:
            tg_file = await self._bot.get_file(file_id)
            suffix = Path(tg_file.file_path).suffix.lstrip(".")
            return suffix or default
        except Exception:  # noqa: BLE001
            return default

    @staticmethod
    def _sha256(path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def pending_text(submission: Submission) -> str:
        total = len(submission.votes)
        minutes_left = max(0, int((submission.deadline - utcnow()).total_seconds() // 60))
        return (
            f"🖼 Новый мем (id {submission.id})\n"
            f"⏳ Осталось {minutes_left} мин.\n\n"
            f"✅ Смешно: {submission.votes_for} / ❌ Не смешно: {submission.votes_against}\n"
            f"Проголосовало {total}"
        )

    async def _edit_vote_message(self, submission: Submission, text: str | None = None) -> None:
        if not submission.reply_message_id:
            return
        markup = vote_keyboard(submission.id) if submission.status == SubmissionStatus.PENDING else empty_keyboard()
        try:
            await self._bot.edit_message_text(
                chat_id=self._cfg.telegram.source_chat_id,
                message_id=submission.reply_message_id,
                text=text or self.pending_text(submission),
                reply_markup=markup,
            )
        except TelegramAPIError as e:
            log.warning("Не удалось обновить сообщение голосования %s: %s", submission.reply_message_id, e)
        else:
            log.debug("Сообщение голосования %s обновлено (submission #%d)", submission.reply_message_id, submission.id)

    async def _safe_reply(self, message: Message, text: str) -> None:
        try:
            await self._bot.send_message(chat_id=message.chat.id, text=text, reply_to_message_id=message.message_id)
        except TelegramAPIError as e:
            log.warning("Не удалось отправить ответ: %s", e)

    def _save(self) -> None:
        self._state.save(prune_before=self._cooldown)
