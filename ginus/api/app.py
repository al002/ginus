"""FastAPI application factory for the local sidecar service.

Only wiring lives here: the storage lifecycle, the shared error-to-response
mapping, authentication middleware and the routers. Business rules belong to
``ginus.services`` and the HTTP routes.
"""

import asyncio
import logging
import secrets
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from ginus.agent.budget import Limits
from ginus.agent.factory import POLICY_VERSION, RunFactory
from ginus.agent.graph import build_graph
from ginus.api.routes.configuration import router as configuration_router
from ginus.api.routes.credentials import router as credentials_router
from ginus.api.routes.providers import router as providers_router
from ginus.api.routes.sessions import router as sessions_router
from ginus.api.routes.tasks import router as tasks_router
from ginus.api.security import ALLOWED_ORIGIN_RE, LocalGuard, load_api_token
from ginus.api.websocket import create_websocket_router
from ginus.api.websocket.connection import SubscriptionHub
from ginus.configuration import config_path
from ginus.credentials import credentials_path
from ginus.errors import AppError, UnavailableError
from ginus.persistence.app_db.runs import RunRepository
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.persistence.app_db.tasks import TaskRepository
from ginus.persistence.app_db.workspaces import WorkspaceRepository
from ginus.persistence.conversations import ConversationStore
from ginus.policy import PolicyEngine
from ginus.services.agent import AgentService
from ginus.services.sessions import SessionService
from ginus.services.task_scheduler import TaskScheduler
from ginus.services.tasks import TaskLaunchError, TaskService
from ginus.storage import bootstrap_database, instance_lock, open_checkpointer

logger = logging.getLogger("ginus")
PROTOCOL_VERSION = 1
PUBLIC_PATHS = ["/v1/health"]


def _now() -> datetime:
    return datetime.now(UTC)


def create_app(
    app_data: Path, port: int, *, clock: Callable[[], datetime] = _now
) -> FastAPI:
    token = load_api_token()
    guard = LocalGuard(port, token)
    data_dir = app_data / "data"
    database_path = data_dir / "app.sqlite3"
    config_file = config_path()
    credentials_file = credentials_path()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with instance_lock(app_data):
            async with running_service(app):
                yield

    @asynccontextmanager
    async def running_service(app: FastAPI):
        await asyncio.to_thread(bootstrap_database, database_path)
        async with open_checkpointer(data_dir / "checkpoints.sqlite3") as checkpointer:
            limits = Limits()
            hub = SubscriptionHub()
            service = AgentService(
                clock=clock,
                graph=build_graph(checkpointer),
                saver=checkpointer,
                hub=hub,
                conversations=ConversationStore(data_dir),
                runs=RunRepository(database_path),
                sessions=SessionRepository(database_path),
                workspaces=WorkspaceRepository(database_path),
                factory=RunFactory(
                    policy=PolicyEngine.default(
                        version=str(POLICY_VERSION), clock=clock
                    ),
                    database_path=database_path,
                    credentials_path=credentials_file,
                    config_path=config_file,
                    limits=limits,
                ),
                limits=limits,
            )
            await service.reconcile()
            wake = asyncio.Event()
            task_repository = TaskRepository(database_path, clock=clock)
            app.state.task_service = TaskService(
                task_repository,
                app.state.session_service,
                service,
                wake=wake.set,
            )
            app.state.checkpointer = checkpointer
            app.state.agent_service = service
            app.state.hub = hub
            scheduler = TaskScheduler(
                app.state.task_service, task_repository, clock=clock, wake=wake
            )
            app.state.task_scheduler = scheduler
            scheduler.start()
            app.state.ready = True
            logger.info("[server] storage ready app_data=%s", app_data)
            try:
                yield
            finally:
                app.state.ready = False
                await scheduler.stop()
                await service.shutdown()

    app = FastAPI(lifespan=lifespan)
    app.state.ready = False
    app.state.app_db_path = database_path
    app.state.config_path = config_file
    app.state.credentials_path = credentials_file
    app.state.session_service = SessionService(database_path, config_file)

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, error: AppError):
        return JSONResponse({"detail": error.code}, status_code=error.status_code)

    @app.exception_handler(TaskLaunchError)
    async def handle_task_launch_error(
        request: Request, error: TaskLaunchError
    ) -> JSONResponse:
        body: dict[str, object] = {"detail": error.code}
        if error.session_id is not None:
            body["session_id"] = str(error.session_id)
        return JSONResponse(body, status_code=error.status_code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, error: RequestValidationError):
        # Validation errors can otherwise echo a submitted API key in the response.
        errors = [
            {key: value for key, value in item.items() if key not in {"input", "ctx"}}
            for item in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": errors})

    async def require_ready(request: Request) -> None:
        if not request.app.state.ready:
            raise UnavailableError("service_not_ready", retryable=True)

    protected = [Depends(guard.require_http), Depends(require_ready)]
    app.include_router(providers_router, dependencies=protected)
    app.include_router(configuration_router, dependencies=protected)
    app.include_router(credentials_router, dependencies=protected)
    app.include_router(sessions_router, dependencies=protected)
    app.include_router(tasks_router, dependencies=protected)

    @app.get("/v1/health", dependencies=[Depends(guard.require_http)])
    async def health():
        return {"ready": app.state.ready, "protocol_version": PROTOCOL_VERSION}

    @app.middleware("http")
    async def require_sidecar_token(request: Request, call_next):
        if request.url.path not in PUBLIC_PATHS:
            authorization = request.headers.get("authorization", "")
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() != "bearer" or not secrets.compare_digest(
                token.encode("utf-8"), guard.token
            ):
                return JSONResponse(
                    {"detail": "invalid_sidecar_token"}, status_code=401
                )
        return await call_next(request)

    # CORS is registered last so it stays outermost: preflight requests pass
    # without a token, and 401 responses still carry CORS headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=ALLOWED_ORIGIN_RE.pattern,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Authorization"],
    )

    app.include_router(create_websocket_router(guard, app.state.session_service))
    return app
