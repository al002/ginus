"""Session creation: workspace directory, workspace metadata and session row.

``session.create`` is idempotent on ``session_id`` so a reconnecting desktop
client can safely retry. Creation is serialized in-process; the workspace
directory is reused if it already exists, which also makes recovery after a
crash between the directory and database steps possible.
"""

import logging
import threading
from pathlib import Path
from uuid import UUID

from ginus.configuration import ConfigStore
from ginus.errors import AppError, ConflictError
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.persistence.app_db.workspaces import WorkspaceRepository
from ginus.persistence.records import Workspace

logger = logging.getLogger("ginus")


class SessionService:
    def __init__(self, database_path: Path, config_path: Path):
        self._sessions = SessionRepository(database_path)
        self._workspaces = WorkspaceRepository(database_path)
        self._config_path = config_path
        self._lock = threading.Lock()

    def create(
        self, *, session_id: UUID, provider_id: UUID, model: str, title: str,
        agent_type: str, task_id: UUID | None = None,
        task_run_source: str | None = None,
    ) -> dict:
        with self._lock:
            return self._create(
                session_id=session_id,
                provider_id=provider_id,
                agent_type=agent_type,
                model=model,
                title=title,
                task_id=task_id,
                task_run_source=task_run_source,
            )

    def _create(
        self, *, session_id: UUID, provider_id: UUID, model: str, title: str,
        agent_type: str, task_id: UUID | None = None,
        task_run_source: str | None = None,
    ) -> dict:
        session_key = str(session_id)
        task_key = str(task_id) if task_id is not None else None
        existing = self._sessions.get(session_key)
        if existing is not None:
            if (
                existing["provider_id"] != str(provider_id)
                or existing["agent_type"] != agent_type
                or existing["model"] != model
                or existing["title"] != title
                or existing["task_id"] != task_key
                or existing.get("task_run_source") != task_run_source
            ):
                raise ConflictError("session_id_conflict")
            workspace = self._workspaces.get(existing["workspace_id"])
            if workspace is None:
                raise AppError("session_workspace_missing", retryable=True)
            return {"session": existing, "workspace": workspace}

        created_directory = False
        try:
            root = ConfigStore(self._config_path).get_workspace_root()
            workspace_path = root / session_key
            created_directory = _ensure_directory(workspace_path)
            try:
                workspace, created_workspace = self._ensure_workspace(
                    workspace_path, title
                )
            except BaseException:
                # Do not leave an empty directory behind if metadata lookup or
                # creation failed after we created it.
                if created_directory:
                    try:
                        workspace_path.rmdir()
                    except OSError:
                        pass
                raise
        except OSError as error:
            logger.warning(
                "[session] workspace preparation failed session_id=%s error=%s",
                session_key,
                type(error).__name__,
            )
            raise AppError("workspace_unavailable", retryable=True) from error

        try:
            session = self._sessions.create(
                {
                    "session_id": session_key,
                    "workspace_id": workspace["workspace_id"],
                    "provider_id": str(provider_id),
                    "model": model,
                    "agent_type": agent_type,
                    "title": title,
                    "extra_roots": [],
                    "task_id": task_key,
                    "task_run_source": task_run_source,
                }
            )
        except BaseException:
            # Leave the workspace row/directory in place when they were not
            # created by this call: they may belong to an earlier, valid one.
            if created_workspace:
                try:
                    self._workspaces.delete(workspace["workspace_id"])
                except Exception:
                    logger.exception(
                        "[session] failed to roll back workspace session_id=%s",
                        session_key,
                    )
            if created_directory:
                try:
                    workspace_path.rmdir()
                except OSError:
                    logger.warning(
                        "[session] failed to remove workspace directory session_id=%s",
                        session_key,
                    )
            raise
        return {"session": session, "workspace": workspace}

    def _ensure_workspace(
        self, path: Path, title: str
    ) -> tuple[Workspace, bool]:
        """Return the workspace row for ``path``, creating it when needed."""
        info = path.stat()
        identity = f"{info.st_dev}:{info.st_ino}"
        root_path = str(path.resolve())
        workspace = self._workspaces.get_by_root_path(root_path)
        if workspace is None:
            try:
                return (
                    self._workspaces.create(
                        {
                            "name": title,
                            "root_path": root_path,
                            "root_identity": identity,
                        }
                    ),
                    True,
                )
            except ConflictError:
                workspace = self._workspaces.get_by_root_path(root_path)
                if workspace is None:
                    raise
        if workspace["name"] != title or workspace["root_identity"] != identity:
            updated = self._workspaces.update(
                workspace["workspace_id"],
                {"name": title, "root_identity": identity},
            )
            if updated is not None:
                workspace = updated
        return workspace, False


def _ensure_directory(path: Path) -> bool:
    """Create the workspace directory if absent; return whether it was created."""
    try:
        path.mkdir(parents=True, mode=0o700)
        return True
    except FileExistsError:
        if not path.is_dir():
            raise NotADirectoryError(str(path)) from None
        return False
