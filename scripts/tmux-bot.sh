#!/usr/bin/env bash
# Управление ботом в tmux-сессии: start|stop|restart|build|status|logs.
# Бот работает как foreground `docker compose up` внутри detached tmux-сессии:
# живёт после отключения SSH, логи видны через `tmux attach` / `logs`.
#
# Переопределяемые переменные окружения:
#   APP_DIR      — каталог репозитория на сервере (default: ~/memeShitposterBot)
#   TMUX_SESSION — имя tmux-сессии (default: memebot)
set -euo pipefail

APP_DIR="${APP_DIR:-$HOME/memeShitposterBot}"
TMUX_SESSION="${TMUX_SESSION:-memebot}"

detect_compose() {
    if docker compose version >/dev/null 2>&1; then
        echo "docker compose"
    elif command -v docker-compose >/dev/null 2>&1; then
        echo "docker-compose"
    else
        return 1
    fi
}

if ! COMPOSE="$(detect_compose)"; then
    echo "ERROR: docker compose не найден (нужен docker или плагин compose)" >&2
    exit 1
fi

if [ ! -d "$APP_DIR" ]; then
    echo "ERROR: каталог $APP_DIR не найден" >&2
    exit 1
fi

start() {
    cd "$APP_DIR"
    if tmux has-session -t "$TMUX_SESSION" 2>/dev/null; then
        echo "Сессия $TMUX_SESSION уже запущена (перезапустите: restart)"
        return 0
    fi
    tmux new-session -d -s "$TMUX_SESSION" -c "$APP_DIR" "$COMPOSE up --force-recreate"
    sleep 5
    if ! tmux has-session -t "$TMUX_SESSION" 2>/dev/null; then
        echo "ERROR: сессия умерла сразу после запуска, последние логи:" >&2
        $COMPOSE logs --tail 30 2>&1 || true
        exit 1
    fi
    echo "Бот запущен в tmux-сессии '$TMUX_SESSION'"
    echo "  логи:  tmux attach -t $TMUX_SESSION  (отключение: Ctrl-b d)"
}

stop() {
    # Убийство сессии шлёт сигнал foreground compose up — контейнер останавливается штатно.
    tmux kill-session -t "$TMUX_SESSION" 2>/dev/null || true
    (cd "$APP_DIR" && $COMPOSE down --remove-orphans --timeout 10) 2>/dev/null || true
    echo "Бот остановлен"
}

build() {
    cd "$APP_DIR"
    echo "Сборка образа локально (без registry)..."
    $COMPOSE build
}

status() {
    if tmux has-session -t "$TMUX_SESSION" 2>/dev/null; then
        echo "tmux-сессия '$TMUX_SESSION': запущена"
    else
        echo "tmux-сессия '$TMUX_SESSION': не запущена"
    fi
    (cd "$APP_DIR" && $COMPOSE ps) 2>/dev/null || true
}

logs() {
    if ! tmux has-session -t "$TMUX_SESSION" 2>/dev/null; then
        echo "Сессия '$TMUX_SESSION' не запущена" >&2
        exit 1
    fi
    exec tmux attach -t "$TMUX_SESSION"
}

case "${1:-status}" in
    start)   start ;;
    stop)    stop ;;
    restart) stop; start ;;
    build)   build ;;
    status)  status ;;
    logs)    logs ;;
    *)
        echo "Использование: $0 {start|stop|restart|build|status|logs}" >&2
        exit 2
        ;;
esac