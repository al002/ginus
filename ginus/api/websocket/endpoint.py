import asyncio
import logging
from uuid import uuid4

from fastapi import APIRouter, WebSocket
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from ginus.api.security import WS_PROTOCOL, LocalGuard
from ginus.api.websocket.dispatcher import UnknownCommand
from ginus.api.websocket.handlers import create_command_dispatcher, request_id_from
from ginus.errors import AppError
from ginus.services.sessions import SessionService

logger = logging.getLogger("ginus")
HEARTBEAT_TIMEOUT_SECONDS = 60


def create_websocket_router(
    guard: LocalGuard,
    session_service: SessionService,
    heartbeat_timeout_seconds: float | None = None,
) -> APIRouter:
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
        await websocket.accept(subprotocol=WS_PROTOCOL)
        await websocket.send_json(
            {
                "type": "ready",
                "protocol_version": 1,
                "server_id": server_id,
            }
        )
        dispatcher = create_command_dispatcher(session_service)
        try:
            while True:
                raw = await asyncio.wait_for(
                    websocket.receive_json(), timeout=heartbeat_timeout
                )
                request_id = request_id_from(raw)
                try:
                    await dispatcher.dispatch(websocket, raw)
                except (UnknownCommand, ValidationError):
                    await _send_error(
                        websocket,
                        request_id,
                        "invalid_command",
                        message="Invalid command",
                    )
                except AppError as error:
                    await _send_error(
                        websocket, request_id, error.code, error.retryable
                    )
                except WebSocketDisconnect:
                    raise
                except Exception:
                    # One bad command must not tear down the connection; the
                    # client can retry or report with the request_id.
                    logger.exception("[ws] command failed")
                    await _send_error(websocket, request_id, "internal_error")
        except TimeoutError:
            await websocket.close(code=4408, reason="heartbeat_timeout")
        except WebSocketDisconnect:
            pass
        except ValueError:
            await websocket.close(code=1003)

    return router


async def _send_error(
    websocket: WebSocket,
    request_id,
    code: str,
    retryable: bool = False,
    message: str | None = None,
) -> None:
    await websocket.send_json(
        {
            "type": "error",
            "request_id": request_id,
            "error": {
                "code": code,
                "message": code if message is None else message,
                "retryable": retryable,
            },
        }
    )
