import logging
from pathlib import Path

from ginus.api.websocket.schemas import SessionCreatePayload
from ginus.configuration import ConfigStore, ConfigStoreError
from ginus.persistence.app_db.sessions import SessionConflict, SessionRepository
from ginus.persistence.app_db.workspaces import WorkspaceConflict, WorkspaceRepository

logger = logging.getLogger("ginus")


class SessionCreateError(Exception):
    def __init__(self, code: str, *, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


class SessionCreateHandler:
    def __init__(self, database_path: Path, config_path: Path):
        self.sessions = SessionRepository(database_path)
        self.workspaces = WorkspaceRepository(database_path)
        self.config_path = config_path

    def handle(self, payload: SessionCreatePayload) -> dict:
        try:
            existing = self.sessions.get(str(payload.session_id))
            if existing is not None:
                if (
                    existing["provider_id"] != str(payload.provider_id)
                    or existing["model"] != payload.model
                    or existing["title"] != payload.title
                ):
                    raise SessionConflict("session_id_conflict")
                return {
                    "session": existing,
                    "workspace": self.workspaces.get(existing["workspace_id"]),
                }

            root = ConfigStore(self.config_path).get_workspace_root()
            workspace_path = root / str(payload.session_id)
            workspace_path.mkdir(parents=True, mode=0o700)
            workspace = None
            try:
                info = workspace_path.stat()
                workspace = self.workspaces.create(
                    {
                        "name": payload.title,
                        "root_path": str(workspace_path.resolve()),
                        "root_identity": f"{info.st_dev}:{info.st_ino}",
                    }
                )
                session = self.sessions.create(
                    {
                        "session_id": str(payload.session_id),
                        "workspace_id": workspace["workspace_id"],
                        "provider_id": str(payload.provider_id),
                        "model": payload.model,
                        "title": payload.title,
                        "extra_roots": [],
                    }
                )
            except Exception:
                if workspace is not None:
                    self.workspaces.delete(workspace["workspace_id"])
                workspace_path.rmdir()
                raise
            return {"session": session, "workspace": workspace}
        except (SessionConflict, WorkspaceConflict) as error:
            raise SessionCreateError(error.code) from error
        except ConfigStoreError as error:
            raise SessionCreateError(str(error)) from error
        except OSError as error:
            logger.warning(
                "[session] workspace creation failed session_id=%s error=%s",
                payload.session_id,
                type(error).__name__,
            )
            raise SessionCreateError("workspace_unavailable", retryable=True) from error
