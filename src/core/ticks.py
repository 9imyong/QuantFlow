import asyncio
import json
from contextlib import suppress

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from core import toss

slots = asyncio.Semaphore(2)


class Ticks(AsyncJsonWebsocketConsumer):
    task = None

    async def connect(self):
        symbol = self.scope["url_route"]["kwargs"]["symbol"]
        if not await database_sync_to_async(toss.owner)(self.scope["user"]):
            return await self.close()
        await self.accept()
        self.task = asyncio.create_task(self.relay(symbol))

    async def disconnect(self, code):
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task

    async def relay(self, symbol):
        try:
            async with slots:
                bearer = await asyncio.to_thread(toss.token)
                async with connect(
                    "wss://openapi-ws.tossinvest.com/ws/v1",
                    additional_headers={"Authorization": "Bearer " + bearer},
                    ping_interval=45,
                    close_timeout=2,
                    proxy=None,
                ) as ws:
                    market = "kr" if len(symbol) == 6 and symbol[0].isdigit() else "us"
                    topic = "trade:" + market
                    await ws.send(json.dumps([{"type": topic, "codes": [symbol]}]))
                    async for raw in ws:
                        frame = json.loads(raw)
                        if frame["type"] == "subscriptions":
                            if frame.get("rejected"):
                                break
                            await self.send_json({"ready": True})
                        elif frame["type"] == "error":
                            break
                        elif frame.get("topic") == topic + ":" + symbol:
                            tick = frame["data"]
                            await self.send_json(
                                {"price": tick["price"], "timestamp": tick["timestamp"]}
                            )
        except (OSError, ValueError, KeyError, TypeError, WebSocketException):
            pass
        await self.close()
