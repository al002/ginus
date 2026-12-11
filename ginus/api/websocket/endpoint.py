import asyncio
import logging
import re
import secrets
from uuid import uuid4

from fastapi import APIRouter, WebSocket
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from ginus.api.websocket.dispatcher import UnknownCommand
from ginus.api.websocket.handlers import create_command_dispatcher, request_id_from
from ginus.api.websocket.session_create import SessionCreateHandler

logger = logging.getLogger("ginus")
HEARTBEAT_TIMEOUT_SECONDS = 60
WS_PROTOCOL = "ginus.v1"


def create_websocket_router(
    port: int,
    allowed_origin_re: re.Pattern,
    expected_token: bytes,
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
        if websocket.headers.get("host") != f"127.0.0.1:{port}" or not allowed_origin_re.fullmatch(
            websocket.headers.get("origin") or ""
        ):
            await websocket.close(code=1008)
            return
        protocols = websocket.scope.get("subprotocols", [])
        credentials = [value[5:] for value in protocols if value.startswith("auth.")]
        if (
            protocols.count(WS_PROTOCOL) != 1
            or len(credentials) != 1
            or not secrets.compare_digest(credentials[0].encode("utf-8"), expected_token)
        ):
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
        dispatcher = create_command_dispatcher(
            SessionCreateHandler(
                websocket.app.state.app_db_path, websocket.app.state.config_path
            )
        )
        try:
            while True:
                raw = await asyncio.wait_for(
                    websocket.receive_json(), timeout=heartbeat_timeout
                )
                try:
                    await dispatcher.dispatch(websocket, raw)
                except (UnknownCommand, ValidationError):
                    await websocket.send_json(
                        {
                            "type": "error",
                            "request_id": request_id_from(raw),
                            "error": {
                                "code": "invalid_command",
                                "message": "Invalid command",
                                "retryable": False,
                            },
                        }
                    )
                    continue
        except TimeoutError:
            await websocket.close(code=4408, reason="heartbeat_timeout")
        except WebSocketDisconnect:
            pass
        except ValueError:
            await websocket.close(code=1003)

    return router
