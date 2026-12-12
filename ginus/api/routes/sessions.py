"""Session metadata over the local HTTP API."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from ginus.api.schemas import SessionResponse, SessionUpdate
from ginus.errors import NotFoundError
from ginus.persistence.app_db.sessions import SessionRepository

router = APIRouter(prefix="/v1/sessions", tags=["sessions"])


def get_repository(request: Request) -> SessionRepository:
    return SessionRepository(request.app.state.app_db_path)


Repository = Annotated[SessionRepository, Depends(get_repository)]


@router.get("", response_model=list[SessionResponse])
def list_sessions(
    repository: Repository,
    deletion_state: Literal["active", "deleting"] | None = None,
):
    return repository.list(deletion_state=deletion_state)


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(session_id: UUID, repository: Repository):
    session = repository.get(str(session_id))
    if session is None:
        raise NotFoundError("session_not_found")
    return session


@router.patch("/{session_id}", response_model=SessionResponse)
def update_session(session_id: UUID, payload: SessionUpdate, repository: Repository):
    session = repository.update(
        str(session_id), payload.model_dump(mode="json", exclude_unset=True)
    )
    if session is None:
        raise NotFoundError("session_not_found")
    return session


@router.delete("/{session_id}", status_code=204, response_class=Response)
def delete_session(session_id: UUID, repository: Repository):
    if repository.prepare_delete(str(session_id)) is None:
        raise NotFoundError("session_not_found")
    repository.delete(str(session_id))
    return Response(status_code=204)
