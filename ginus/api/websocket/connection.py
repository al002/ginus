import asyncio
import logging
from contextlib import suppress

from fastapi import WebSocket

logger = logging.getLogger("ginus")

SLOW_CONSUMER_CLOSE_CODE = 4409


class ClientConnection:
    def __init__(self, websocket: WebSocket):
        self.websocket = websocket
        self._queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=1024)
        self._closed = False
        self._sender = asyncio.create_task(self._send_loop())

    def send_nowait(self, event: dict) -> None:
        """Queue an event and disconnect clients that cannot keep up."""
        if self._closed:
            return
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            # Keep the close operation out of the synchronous broadcast path.
            # The flag prevents a full queue from scheduling many close tasks.
            self._closed = True
            asyncio.create_task(self.close(SLOW_CONSUMER_CLOSE_CODE))

    async def _send_loop(self) -> None:
        try:
            while True:
                await self.websocket.send_json(await self._queue.get())
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("[ws] sender stopped", exc_info=True)
            self._closed = True

    async def close(self, code: int = 1000, reason: str = "") -> None:
        if self._closed and self._sender.done():
            return
        self._closed = True
        self._sender.cancel()
        with suppress(asyncio.CancelledError):
            await self._sender
        with suppress(Exception):
            await self.websocket.close(code=code, reason=reason)


class SubscriptionHub:
    def __init__(self) -> None:
        self._subs: dict[str, set[ClientConnection]] = {}

    def subscribe(self, connection: ClientConnection, session_id: str) -> None:
        self._subs.setdefault(session_id, set()).add(connection)

    def remove(self, connection: ClientConnection) -> None:
        empty = []
        for session_id, members in self._subs.items():
            members.discard(connection)
            if not members:
                empty.append(session_id)
        for session_id in empty:
            del self._subs[session_id]

    def emit(self, session_id: str, event: dict) -> None:
        for connection in tuple(self._subs.get(session_id, ())):
            connection.send_nowait(event)
