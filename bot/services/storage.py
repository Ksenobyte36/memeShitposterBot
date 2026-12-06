"""Хранилище изображений на файловой системе."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterable

log = logging.getLogger(__name__)


class StorageService:
    def __init__(self, images_dir: Path) -> None:
        self.images_dir = Path(images_dir)
        self.images_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, submission_id: int, ext: str = "jpg") -> Path:
        return self.images_dir / f"{submission_id}.{ext}"

    def delete(self, path: str | Path) -> None:
        if not path or Path(path) == Path("."):
            return
        try:
            os.remove(Path(path))
            log.debug("Файл удалён: %s", path)
        except FileNotFoundError:
            log.debug("Файл не найден (уже удалён): %s", path)
        except OSError as e:
            log.warning("Не удалось удалить файл %s: %s", path, e)

    def cleanup_orphans(self, valid_paths: Iterable[str]) -> int:
        """Удалить файлы, которых нет среди активных записей. Возвращает число удалённых."""
        valid = {Path(p) for p in valid_paths}
        removed = 0
        for file in self.images_dir.iterdir():
            if file.is_file() and file not in valid:
                self.delete(file)
                removed += 1
        if removed:
            log.info("Удалено осиротевших файлов: %d", removed)
        return removed
