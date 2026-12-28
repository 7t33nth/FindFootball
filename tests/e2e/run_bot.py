"""Настоящий запуск бота, только вместо Telegram местный сервер: python -m tests.e2e.run_bot URL."""

import sys
from functools import partial

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer

from app import main

if __name__ == "__main__":
    server = TelegramAPIServer.from_base(sys.argv[1])
    vars(main)["Bot"] = partial(Bot, session=AiohttpSession(api=server))
    main.main()
