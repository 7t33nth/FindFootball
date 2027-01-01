"""Настройки окружения и все числа, которые определяют поведение бота."""

import tempfile
from datetime import time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

TIMEZONE: Final = ZoneInfo("Asia/Almaty")

# Создание игры
DAYS_AHEAD: Final = 90  # дальше игру не назначить: скорее всего, это опечатка в дате
MAX_PLAYERS_LIMIT: Final = 200
MAX_PRICE: Final = 10_000_000
MAX_PLACE_LENGTH: Final = 100
MAX_LINK_LENGTH: Final = 1000
MAX_RULES_LENGTH: Final = 500
DIALOG_TTL: Final = timedelta(days=1)

# Приглашения и ссылка
MAX_CHATS_PER_GAME: Final = 5
PUBLIC_CODE_BYTES: Final = 16  # 128 бит

# Подтверждение после переноса, смены места или подорожания
CONFIRM_WINDOW: Final = timedelta(hours=24)
CONFIRM_LATEST: Final = timedelta(hours=3)  # не позже чем за столько до игры
CONFIRM_LAST_CALL: Final = timedelta(hours=2)  # ещё одно напоминание до потери места

# Недобор
SHORTAGE_INVITE_FIELD: Final = timedelta(hours=24)
SHORTAGE_INVITE_GATHERING: Final = timedelta(hours=48)
SHORTAGE_NOTICE: Final = timedelta(hours=3)

# «Сбор» без поля
BOOKING_HOLD: Final = timedelta(minutes=30)
GATHERING_DEADLINE: Final = timedelta(hours=24)
GATHERING_DEADLINE_SHORT: Final = timedelta(hours=3)
GATHERING_MIN_LEAD: Final = timedelta(hours=3)
GATHERING_ANSWER_WINDOW: Final = timedelta(hours=1)

# Напоминания и явка
REMINDER_DAY: Final = timedelta(hours=24)
REMINDER_SOON: Final = timedelta(hours=2)
AUTO_FINISH_TIME: Final = time(10, 0)  # на следующий день, если окончание не указано
LATE_REFUSAL: Final = timedelta(hours=3)
ATTENDANCE_WINDOW: Final = timedelta(hours=24)
ATTENDANCE_BUTTONS: Final = 98  # Telegram разрешает не больше 100 кнопок под сообщением
GLOBAL_STATS_SIZE: Final = 20
GAMES_SHOWN: Final = 20

# Фоновые задачи
TICK_SECONDS: Final = 30
SHUTDOWN_SECONDS: Final = 15  # столько ждём начатое при остановке: сначала нажатия, потом отправку
HEARTBEAT_SECONDS: Final = 120
HEARTBEAT_FILE: Final = Path(tempfile.gettempdir()) / "findfootball.alive"
ALERT_REPEAT_SECONDS: Final = 3600  # об одном и том же сбое пишем владельцу не чаще
ALERTS_AT_ONCE: Final = 10  # и не больше стольких разных за это время
CARD_EDIT_INTERVAL: Final = 3.0
NOTICE_BATCH: Final = 50
MENTIONS_PER_MESSAGE: Final = 50  # больше имён может не уместиться в одно сообщение
NOTICE_LOCK: Final = timedelta(minutes=5)
NOTICE_MAX_ATTEMPTS: Final = 5
NOTICE_RETRY_DELAY: Final = timedelta(minutes=1)

# Лимиты Telegram
CHAT_INTERVAL: Final = 1.0
GROUP_PER_MINUTE: Final = 20
TOTAL_PER_SECOND: Final = 30
RETRY_AFTER_ATTEMPTS: Final = 3
RETRY_AFTER_MAX_WAIT: Final = 60
MESSAGE_LIMIT: Final = 4096
# Страница из docs/map: открывает адрес или координаты после # в карте телефона
MAP_PAGE: Final = "https://7t33nth.github.io/FindFootball/map/"


class DatabaseSettings(BaseSettings):
    """Настройки для команд, которым не нужен токен бота: миграции, скрипты, тесты."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,  # иначе в ошибку о пустом поле попали бы соседние секреты
    )

    database_url: str = "postgresql+asyncpg://football:football@localhost:5432/football"
    test_database_url: str = "postgresql+asyncpg://football:football@localhost:5433/football_test"
    admin_telegram_id: int | None = None

    @field_validator("admin_telegram_id", mode="before")
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return None if value == "" else value


class Settings(DatabaseSettings):
    """Настройки бота из переменных окружения и файла .env."""

    bot_token: SecretStr
    bot_name: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
