import logging
import os
import re
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypedDict
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError
from starlette.responses import JSONResponse
from starlette.websockets import WebSocketDisconnect

from ginus.api.routes.configuration import router as configuration_router
from ginus.api.routes.providers import router as providers_router
from ginus.configuration import config_path

logger = logging.getLogger("ginus")
PROTOCOL_VERSION = 1
PUBLIC_PATHS = ["/v1/health"]
ALLOWED_ORIGIN_RE = re.compile(
    r"^(tauri://localhost"
    r"|https?://localhost(:\d+)?"
    r"|https?://127\.0\.0\.1(:\d+)?"
    r"|https?://tauri\.localhost)$"
)


class ProbeState(TypedDict):
    value: str


class DebugMessage(BaseModel):
    message_id: UUID
    text: str = Field(min_length=1, max_length=4000)


class DebugCommand(BaseModel):
    type: Literal["debug.send"]
    request_id: UUID
    payload: DebugMessage


def create_app(app_data: Path, port: int) -> FastAPI:
    api_token = os.environ.get("GINUS_API_TOKEN")
    if not api_token:
        raise RuntimeError("GINUS_API_TOKEN is required")
    expected_token = api_token.encode("utf-8")
    user_config_path = config_path()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        data = app_data / "data"
        (data / "sessions").mkdir(parents=True, exist_ok=True, mode=0o700)
        connection = sqlite3.connect(data / "app.sqlite3")
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = FULL")
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'schema_migrations'"
            ).fetchone()

            if exists is None:
                ddl_path = (
                    Path(__file__).parents[1] / "persistence/app_db/001_initial.sql"
                )
                ddl = ddl_path.read_text(encoding="utf-8")
                # DDL 文件中的 PRAGMA 已在上面执行，建表与版本登记同事务提交。
                ddl = "\n".join(
                    line
                    for line in ddl.splitlines()
                    if not line.strip().upper().startswith("PRAGMA ")
                )
                connection.executescript("BEGIN IMMEDIATE;\n" + ddl)
                connection.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (1, datetime.now(UTC).isoformat()),
                )
                connection.commit()

            versions = connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()

            if versions != [(1,)]:
                raise RuntimeError("Unsupported app database schema")

            async with AsyncSqliteSaver.from_conn_string(
                str(data / "checkpoints.sqlite3")
            ) as saver:
                await saver.setup()
                builder = StateGraph(ProbeState)
                builder.add_node("probe", lambda state: {"value": state["value"]})
                builder.add_edge(START, "probe")
                builder.add_edge("probe", END)
                graph = builder.compile(checkpointer=saver)
                thread_id = "startup-" + str(uuid4())
                config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
                await graph.ainvoke({"value": "ok"}, config, durability="sync")
                snapshot = await graph.aget_state(config)
                if snapshot.values.get("value") != "ok":
                    raise RuntimeError("Checkpoint read/write probe failed")
                await saver.adelete_thread(thread_id)
                app.state.ready = True
                logger.info("[server] storage ready app_data=%s", app_data)
                try:
                    yield
                finally:
                    app.state.ready = False
        finally:
            connection.close()

    async def authorize(request: Request):
        if request.headers.get("host") != f"127.0.0.1:{port}":
            raise HTTPException(status_code=403, detail="host_not_allowed")
        origin = request.headers.get("origin")
        if origin is None or not ALLOWED_ORIGIN_RE.fullmatch(origin):
            raise HTTPException(status_code=403, detail="origin_not_allowed")

    app = FastAPI(lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, error: RequestValidationError):
        # Validation errors can otherwise echo a submitted API key in the response.
        errors = [
            {k: v for k, v in item.items() if k not in {"input", "ctx"}}
            for item in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": errors})

    app.state.ready = False
    app.state.app_db_path = app_data / "data" / "app.sqlite3"
    app.state.config_path = user_config_path
    app.include_router(providers_router, dependencies=[Depends(authorize)])
    app.include_router(configuration_router, dependencies=[Depends(authorize)])

    @app.middleware("http")
    async def require_sidecar_token(request: Request, call_next):
        if request.url.path not in PUBLIC_PATHS:
            authorization = request.headers.get("authorization", "")
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() != "bearer" or not secrets.compare_digest(
                token.encode("utf-8"), expected_token
            ):
                return JSONResponse(
                    {"detail": "invalid_sidecar_token"}, status_code=401
                )
        return await call_next(request)

    # CORS 放在外层，预检请求可直接通过，401 响应也带有 CORS header。
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=ALLOWED_ORIGIN_RE.pattern,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.get("/v1/health", dependencies=[Depends(authorize)])
    async def health():
        return {"ready": app.state.ready, "protocol_version": PROTOCOL_VERSION}

    server_id = str(uuid4())

    @app.websocket("/v1/ws")
    async def websocket_endpoint(websocket: WebSocket):
        if websocket.headers.get(
            "host"
        ) != f"127.0.0.1:{port}" or not ALLOWED_ORIGIN_RE.fullmatch(
            websocket.headers.get("origin") or ""
        ):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        await websocket.send_json(
            {
                "type": "ready",
                "protocol_version": PROTOCOL_VERSION,
                "server_id": server_id,
            }
        )
        try:
            while True:
                raw = await websocket.receive_json()
                try:
                    command = DebugCommand.model_validate(raw)
                except ValidationError:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "request_id": raw.get("request_id")
                            if isinstance(raw, dict)
                            else None,
                            "error": {
                                "code": "invalid_command",
                                "message": "Invalid debug command",
                                "retryable": False,
                            },
                        }
                    )
                    continue
                body = command.payload
                logger.info("[message] id=%s text=%r", body.message_id, body.text)
                await websocket.send_json(
                    {
                        "type": "ack",
                        "request_id": str(command.request_id),
                        "command": command.type,
                        "payload": {
                            "message_id": str(body.message_id),
                            "text": f"server received：{body.text}",
                        },
                    }
                )
        except TimeoutError:
            await websocket.close(code=4401)
        except WebSocketDisconnect:
            pass
        except ValueError:
            await websocket.close(code=1003)

    return app
