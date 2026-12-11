import logging
from typing import Any

from fastapi import WebSocket

from ginus.api.websocket.dispatcher import CommandDispatcher
from ginus.api.websocket.schemas import DebugCommand, PingCommand, SessionCreateCommand
from ginus.api.websocket.session_create import SessionCreateError, SessionCreateHandler

logger = logging.getLogger("ginus")


async def handle_ping(websocket: WebSocket, command: PingCommand) -> None:
    await websocket.send_json(
        {
            "type": "ack",
            "request_id": str(command.request_id),
            "command": command.type,
            "payload": {"pong": True},
        }
    )


async def handle_debug_message(websocket: WebSocket, command: DebugCommand) -> None:
    message = command.payload
    logger.info("[message] id=%s text=%r", message.message_id, message.text)
    await websocket.send_json(
        {
            "type": "ack",
            "request_id": str(command.request_id),
            "command": command.type,
            "payload": {
                "message_id": str(message.message_id),
                "text": f"server received：{message.text}",
            },
        }
    )


def create_command_dispatcher(session_handler: SessionCreateHandler) -> CommandDispatcher:
    dispatcher = CommandDispatcher()
    dispatcher.register("ping", PingCommand, handle_ping)
    dispatcher.register("debug.send", DebugCommand, handle_debug_message)

    async def create_session(websocket: WebSocket, command: SessionCreateCommand):
        try:
            result = session_handler.handle(command.payload)
        except SessionCreateError as error:
            await websocket.send_json(
                {
                    "type": "error",
                    "request_id": str(command.request_id),
                    "error": {
                        "code": error.code,
                        "message": error.code,
                        "retryable": error.retryable,
                    },
                }
            )
            return
        await websocket.send_json(
            {
                "type": "ack",
                "request_id": str(command.request_id),
                "command": command.type,
                "payload": result,
            }
        )

    dispatcher.register("session.create", SessionCreateCommand, create_session)
    return dispatcher


def request_id_from(raw: Any) -> Any:
    try:
        return raw["request_id"]
    except (KeyError, TypeError):
        return None
