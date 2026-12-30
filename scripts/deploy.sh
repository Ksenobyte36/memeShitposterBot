#!/usr/bin/env bash
# Автодеплой на сервере: обновить код → собрать образ локально (без registry)
# → перезапустить бота в tmux-сессии.
#
# Вызывается из GitHub Actions (Deploy workflow) или вручную на сервере:
#   bash scripts/deploy.sh
#
# Переопределяемые переменные окружения:
#   APP_DIR       — каталог репозитория (default: ~/memeShitposterBot)
#   DEPLOY_BRANCH — ветка для деплоя (default: main)
#   TMUX_SESSION  — имя tmux-сессии (default: memebot)
set -euo pipefail

APP_DIR="${APP_DIR:-$HOME/memeShitposterBot}"
DEPLOY_BRANCH="${DEPLOY_BRANCH:-main}"
export APP_DIR TMUX_SESSION="${TMUX_SESSION:-memebot}"

log() { echo "[deploy $(date -u '+%Y-%m-%d %H:%M:%S'Z)] $*"; }

command -v docker >/dev/null 2>&1 || { log "ERROR: docker не установлен"; exit 1; }
command -v tmux   >/dev/null 2>&1 || { log "ERROR: tmux не установлен"; exit 1; }
command -v git    >/dev/null 2>&1 || { log "ERROR: git не установлен"; exit 1; }

log "Обновление кода (ветка $DEPLOY_BRANCH)..."
cd "$APP_DIR"
git rev-parse --git-dir >/dev/null 2>&1 || { log "ERROR: $APP_DIR не является git-репозиторием"; exit 1; }
git fetch --prune origin "$DEPLOY_BRANCH"
git checkout "$DEPLOY_BRANCH"
git reset --hard "origin/$DEPLOY_BRANCH"
log "Коммит: $(git rev-parse --short HEAD) — $(git log -1 --pretty=%s)"

# .env и config.yaml не лежат в git — проверяем, что они на месте.
for f in .env config.yaml; do
    [ -f "$f" ] || { log "ERROR: нет файла $f в $APP_DIR — создайте вручную (см. README)"; exit 1; }
done

log "Остановка старого контейнера..."
bash scripts/tmux-bot.sh stop

log "Сборка образа (локально, без registry)..."
bash scripts/tmux-bot.sh build

log "Запуск в tmux..."
bash scripts/tmux-bot.sh start

log "Деплой завершён. Статус:"
bash scripts/tmux-bot.sh status