"""Запуск бота: python -m app.main."""

import asyncio
import contextlib
import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app import config
from app.application import build_application
from app.config import get_settings
from app.db.session import create_engine, create_sessions
from app.domain.clock import SystemClock
from app.handlers.common import set_commands
from app.health import beat


async def run() -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    bot = Bot(
        settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    application = build_application(
        bot,
        create_sessions(engine),
        SystemClock(),
        bot_name=settings.bot_name,
        owner_id=settings.admin_telegram_id,
        alive=beat,
    )
    try:
        await set_commands(bot)
        application.background.start()
        try:
            # Нажатия, которые уже обрабатываются, доходят до конца, и только потом
            # останавливается отправка
            await application.dispatcher.start_polling(
                bot, close_bot_session=False, tasks_shutdown_timeout=config.SHUTDOWN_SECONDS
            )
        finally:
            await application.background.stop()
    finally:
        await bot.session.close()
        await engine.dispose()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run())


if __name__ == "__main__":
    main()
