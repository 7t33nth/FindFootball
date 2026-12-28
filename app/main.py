"""Запуск бота: python -m app.main."""

import asyncio
import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.application import build_application
from app.config import get_settings
from app.db.session import create_engine, create_sessions
from app.domain.clock import SystemClock
from app.handlers.common import set_commands


async def run() -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    bot = Bot(
        settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    application = build_application(
        bot, create_sessions(engine), SystemClock(), bot_name=settings.bot_name
    )
    await set_commands(bot)
    application.background.start()
    try:
        await application.dispatcher.start_polling(bot)
    finally:
        await application.background.stop()
        await engine.dispose()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    asyncio.run(run())


if __name__ == "__main__":
    main()
