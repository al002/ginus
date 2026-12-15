from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel

from ginus.api.websocket.connection import ClientConnection

CommandHandler = Callable[[ClientConnection, Any], Awaitable[None]]


class UnknownCommand(Exception):
    pass


class CommandDispatcher:
    def __init__(self):
        self._handlers: dict[str, tuple[type[BaseModel], CommandHandler]] = {}

    def register(
        self,
        command_type: str,
        schema: type[BaseModel],
        handler: CommandHandler,
    ) -> None:
        if command_type in self._handlers:
            raise ValueError(f"Duplicate WebSocket command: {command_type}")
        self._handlers[command_type] = (schema, handler)

    async def dispatch(self, websocket: ClientConnection, raw: Any) -> None:
        try:
            schema, handler = self._handlers[raw["type"]]
        except (KeyError, TypeError) as error:
            raise UnknownCommand from error
        command = schema.model_validate(raw)
        await handler(websocket, command)
