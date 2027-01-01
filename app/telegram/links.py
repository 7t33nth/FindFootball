"""Ссылки вида t.me/<бот>?start=..., которые открывают личку с ботом на нужном месте."""

import re
from dataclasses import dataclass

from aiogram import Bot

CREATE = "n_"
GAME = "g_"
INVITE = "i_"
BOOK = "b_"


async def bot_link(bot: Bot, payload: str = "") -> str:
    username = (await bot.me()).username
    return f"https://t.me/{username}?start={payload}" if payload else f"https://t.me/{username}"


@dataclass(frozen=True, slots=True)
class CreateTarget:
    """Чат и тема, где вызвали /creategame."""

    chat_code: str
    thread_id: int | None


def create_payload(chat_code: str, thread_id: int | None) -> str:
    return f"{CREATE}{thread_id or 0}_{chat_code}"


def parse_create_payload(payload: str) -> CreateTarget | None:
    match = re.fullmatch(CREATE + r"([0-9]{1,18})_([A-Za-z0-9_-]{1,32})", payload)
    return None if match is None else CreateTarget(match[2], int(match[1]) or None)
