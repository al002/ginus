import asyncio
import logging
from uuid import uuid4

from fastapi import APIRouter, WebSocket
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from ginus.api.security import WS_PROTOCOL, LocalGuard
from ginus.api.websocket.connection import ClientConnection, SubscriptionHub
from ginus.api.websocket.dispatcher import UnknownCommand
from ginus.api.websocket.handlers import create_command_dispatcher, request_id_from
from ginus.errors import AppError
from ginus.services.sessions import SessionService

logger = logging.getLogger("ginus")
HEARTBEAT_TIMEOUT_SECONDS = 60
PROTOCOL_VERSION = 1


def create_websocket_router(
    guard: LocalGuard,
    session_service: SessionService,
    agent_service=None,
    hub: SubscriptionHub | None = None,
    heartbeat_timeout_seconds: float | None = None,
) -> APIRouter:
    # Keep the pre-AgentService third positional argument usable while the
    # service and hub can be supplied positionally by the new wiring.
    if isinstance(agent_service, (int, float)) and hub is None:
        heartbeat_timeout_seconds = float(agent_service)
        agent_service = None
    router = APIRouter()
    server_id = str(uuid4())
    heartbeat_timeout = (
        HEARTBEAT_TIMEOUT_SECONDS
        if heartbeat_timeout_seconds is None
        else heartbeat_timeout_seconds
    )

    @router.websocket("/v1/ws")
    async def websocket_endpoint(websocket: WebSocket):
        if not guard.authenticate_websocket(websocket):
            await websocket.close(code=1008)
            return
        state = websocket.app.state
        if not getattr(state, "ready", True):
            await websocket.close(code=1013, reason="service_not_ready")
            return
        service = (
            agent_service
            if agent_service is not None
            else getattr(state, "agent_service", None)
        )
        connection_hub = hub if hub is not None else getattr(state, "hub", None)
        if connection_hub is None:
            connection_hub = SubscriptionHub()
        dispatcher = create_command_dispatcher(session_service, service, connection_hub)
        await websocket.accept(subprotocol=WS_PROTOCOL)
        await websocket.send_json(
            {
                "type": "ready",
                "protocol_version": PROTOCOL_VERSION,
                "server_id": server_id,
            }
        )
        connection = ClientConnection(websocket)
        try:
            while True:
                raw = await asyncio.wait_for(
                    websocket.receive_json(), timeout=heartbeat_timeout
                )
                if not getattr(state, "ready", True):
                    await connection.close(code=1013, reason="service_not_ready")
                    return
                request_id = request_id_from(raw)
                try:
                    await dispatcher.dispatch(connection, raw)
                except (UnknownCommand, ValidationError):
                    await _send_error(
                        connection,
                        request_id,
                        "invalid_command",
                        message="Invalid command",
                    )
                except AppError as error:
                    await _send_error(
                        connection, request_id, error.code, error.retryable
                    )
                except WebSocketDisconnect:
                    raise
                except Exception:
                    # One bad command must not tear down the connection; the
                    # client can retry or report with the request_id.
                    logger.exception("[ws] command failed")
                    await _send_error(connection, request_id, "internal_error")
        except TimeoutError:
            await connection.close(code=4408, reason="heartbeat_timeout")
        except WebSocketDisconnect:
            pass
        except ValueError:
            await connection.close(code=1003)
        finally:
            connection_hub.remove(connection)
            await connection.close()

    return router


async def _send_error(
    websocket,
    request_id,
    code: str,
    retryable: bool = False,
    message: str | None = None,
) -> None:
    event = {
        "type": "error",
        "request_id": request_id,
        "error": {
            "code": code,
            "message": code if message is None else message,
            "retryable": retryable,
        },
    }
    if isinstance(websocket, ClientConnection):
        websocket.send_nowait(event)
    else:
        await websocket.send_json(event)
