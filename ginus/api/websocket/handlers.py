import asyncio
import logging

from fastapi import WebSocket

from ginus.api.websocket.dispatcher import CommandDispatcher
from ginus.api.websocket.connection import ClientConnection, SubscriptionHub
from ginus.api.websocket.schemas import (
    DebugCommand,
    MessageEditCommand,
    MessageSendCommand,
    PingCommand,
    RunCancelCommand,
    RunDismissCommand,
    RunDecisionCommand,
    RunResumeCommand,
    SessionCreateCommand,
    SessionSubscribeCommand,
)
from ginus.services.sessions import SessionService

logger = logging.getLogger("ginus")


async def _send_json(target, event: dict) -> None:
    if isinstance(target, ClientConnection):
        target.send_nowait(event)
    else:
        await target.send_json(event)


async def _send_ack(target, command: str, request_id, payload) -> None:
    await _send_json(
        target,
        {
            "type": "ack",
            "request_id": str(request_id),
            "command": command,
            "payload": payload,
        },
    )


async def handle_ping(websocket: WebSocket, command: PingCommand) -> None:
    await _send_ack(websocket, command.type, command.request_id, {"pong": True})


async def handle_debug_message(websocket: WebSocket, command: DebugCommand) -> None:
    message = command.payload
    logger.info("[message] id=%s", message.message_id)
    await _send_ack(
        websocket,
        command.type,
        command.request_id,
        {
            "message_id": str(message.message_id),
            "text": f"server received：{message.text}",
        },
    )


async def handle_message_send(connection, command: MessageSendCommand, service) -> None:
    result = await service.submit(
        session_id=command.payload.session_id,
        text=command.payload.text,
    )
    await _send_ack(connection, command.type, command.request_id, result)


async def handle_run_cancel(connection, command: RunCancelCommand, service) -> None:
    result = await service.cancel(
        session_id=command.payload.session_id,
        run_id=command.payload.run_id,
    )
    await _send_ack(connection, command.type, command.request_id, result)


async def handle_run_resume(connection, command: RunResumeCommand, service) -> None:
    result = await service.resume(
        session_id=command.payload.session_id,
        run_id=command.payload.run_id,
    )
    await _send_ack(connection, command.type, command.request_id, result)


async def handle_run_dismiss(connection, command: RunDismissCommand, service) -> None:
    result = await service.dismiss(
        session_id=command.payload.session_id,
        run_id=command.payload.run_id,
    )
    await _send_ack(connection, command.type, command.request_id, result)


async def handle_run_decision(connection, command: RunDecisionCommand, service) -> None:
    result = await service.decide(
        session_id=command.payload.session_id,
        run_id=command.payload.run_id,
        interrupt_id=command.payload.interrupt_id,
        decision=command.payload.decision,
    )
    await _send_ack(connection, command.type, command.request_id, result)


async def handle_session_subscribe(
    connection: ClientConnection,
    command: SessionSubscribeCommand,
    service,
    hub: SubscriptionHub,
) -> None:
    session_id = str(command.payload.session_id)
    # Register before reading the snapshot so an event published in the
    # snapshot window is delivered and can be deduplicated by its seq.
    hub.subscribe(connection, session_id)
    try:
        snapshot = await service.snapshot(session_id, command.payload.after_seq)
    except (Exception, asyncio.CancelledError):
        hub.unsubscribe(connection, session_id)
        raise
    connection.send_nowait(snapshot)
    await _send_ack(connection, command.type, command.request_id, snapshot)


def create_command_dispatcher(
    session_service: SessionService,
    agent_service=None,
    hub: SubscriptionHub | None = None,
) -> CommandDispatcher:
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

    if agent_service is not None:
        if hub is None:
            raise ValueError("hub is required when agent_service is configured")

        async def message_send(connection, command):
            await handle_message_send(connection, command, agent_service)

        async def message_edit(connection, command):
            result = await agent_service.edit(**command.payload.model_dump())
            await _send_ack(connection, command.type, command.request_id, result)

        async def run_cancel(connection, command):
            await handle_run_cancel(connection, command, agent_service)

        async def run_resume(connection, command):
            await handle_run_resume(connection, command, agent_service)

        async def run_dismiss(connection, command):
            await handle_run_dismiss(connection, command, agent_service)

        async def run_decision(connection, command):
            await handle_run_decision(connection, command, agent_service)

        async def session_subscribe(connection, command):
            await handle_session_subscribe(connection, command, agent_service, hub)

        dispatcher.register("message.edit", MessageEditCommand, message_edit)
        dispatcher.register("message.send", MessageSendCommand, message_send)
        dispatcher.register("run.cancel", RunCancelCommand, run_cancel)
        dispatcher.register("run.resume", RunResumeCommand, run_resume)
        dispatcher.register("run.dismiss", RunDismissCommand, run_dismiss)
        dispatcher.register("run.decide", RunDecisionCommand, run_decision)
        dispatcher.register(
            "session.subscribe", SessionSubscribeCommand, session_subscribe
        )
    return dispatcher


def request_id_from(raw) -> object:
    try:
        return raw["request_id"]
    except (KeyError, TypeError):
        return None
