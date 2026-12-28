"""Местный сервер, который отвечает как Telegram: для проверок настоящего процесса бота."""

import asyncio
from collections import defaultdict
from itertools import count
from typing import Any

from aiohttp import web

from tests.e2e.fake_telegram import BOT_USER


class TelegramServer:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []  # всё, что Telegram принял
        self.calls: dict[str, int] = defaultdict(int)
        self.silent = asyncio.Event()  # пока не поставлен, ответы на отправку не приходят
        self.silent.set()
        self._updates: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._ids = count(1)
        self._runner: web.AppRunner | None = None

    async def start(self) -> str:
        app = web.Application()
        app.router.add_post("/bot{token}/{method}", self._handle)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        host, port = self._runner.addresses[0][:2]
        return f"http://{host}:{port}"

    async def stop(self) -> None:
        self.silent.set()
        if self._runner is not None:
            await self._runner.cleanup()

    def press(self, user_id: int, chat_id: int, data: str) -> None:
        user = {"id": user_id, "is_bot": False, "first_name": "Игрок"}
        message = {"message_id": 1, "date": 1, "chat": {"id": chat_id, "type": "supergroup"}}
        number = next(self._ids)
        self._updates.put_nowait(
            {
                "update_id": number,
                "callback_query": {
                    "id": str(number),
                    "from": user,
                    "chat_instance": "1",
                    "message": message,
                    "data": data,
                },
            }
        )

    async def _handle(self, request: web.Request) -> web.Response:
        method = request.match_info["method"]
        form = await request.post()
        self.calls[method] += 1
        match method:
            case "getMe":
                result: Any = BOT_USER.model_dump(mode="json", exclude_none=True)
            case "getUpdates":
                try:
                    async with asyncio.timeout(0.5):
                        result = [await self._updates.get()]
                except TimeoutError:
                    result = []
            case "sendMessage":
                chat_id = int(str(form["chat_id"]))
                self.sent.append((chat_id, str(form["text"])))
                await self.silent.wait()
                chat = {"id": chat_id, "type": "private" if chat_id > 0 else "supergroup"}
                result = {"message_id": next(self._ids), "date": 1, "chat": chat}
            case _:
                result = True
        return web.json_response({"ok": True, "result": result})
