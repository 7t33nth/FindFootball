"""Проверка живости: python -m app.health.

Бот отмечается в файле после каждого прохода расписания, то есть когда работает и сам процесс,
и база. Нет свежей отметки: бот завис или остался без базы.
"""

import sys
import time

from app import config


def beat() -> None:
    config.HEARTBEAT_FILE.touch()


def is_alive() -> bool:
    try:
        last = config.HEARTBEAT_FILE.stat().st_mtime
    except FileNotFoundError:
        return False
    return time.time() - last < config.HEARTBEAT_SECONDS


if __name__ == "__main__":
    sys.exit(0 if is_alive() else 1)
