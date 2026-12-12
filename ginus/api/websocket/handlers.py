import asyncio
import logging

from fastapi import WebSocket

from ginus.api.websocket.dispatcher import CommandDispatcher
from ginus.api.websocket.schemas import DebugCommand, PingCommand, SessionCreateCommand
from ginus.services.sessions import SessionService

logger = logging.getLogger("ginus")


async def _send_ack(websocket: WebSocket, command: str, request_id, payload) -> None:
    await websocket.send_json(
        {
            "type": "ack",
            "request_id": str(request_id),
            "command": command,
            "payload": payload,
        }
    )


async def handle_ping(websocket: WebSocket, command: PingCommand) -> None:
    await _send_ack(websocket, command.type, command.request_id, {"pong": True})


async def handle_debug_message(websocket: WebSocket, command: DebugCommand) -> None:
    message = command.payload
    logger.info("[message] id=%s text=%r", message.message_id, message.text)
    await _send_ack(
        websocket,
        command.type,
        command.request_id,
        {
            "message_id": str(message.message_id),
            "text": f"server received：{message.text}",
        },
    )


def create_command_dispatcher(session_service: SessionService) -> CommandDispatcher:
    dispatcher = CommandDispatcher()
    dispatcher.register("ping", PingCommand, handle_ping)
    dispatcher.register("debug.send", DebugCommand, handle_debug_message)

    async def handle_session_create(
        websocket: WebSocket, command: SessionCreateCommand
    ) -> None:
        # SQLite statements and directory creation block; keep them out of the
        # event loop so ping and other commands stay responsive.
        payload = command.payload
        result = await asyncio.to_thread(
            session_service.create,
            session_id=payload.session_id,
            provider_id=payload.provider_id,
            agent_type=payload.agent_type,
            model=payload.model,
            title=payload.title,
        )
        await _send_ack(websocket, command.type, command.request_id, result)

    dispatcher.register("session.create", SessionCreateCommand, handle_session_create)
    return dispatcher


def request_id_from(raw) -> object:
    try:
        return raw["request_id"]
    except (KeyError, TypeError):
        return None
