"""Session metadata over the local HTTP API."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Response

from ginus.api.dependencies import AgentServiceDep, SessionsDep
from ginus.api.schemas import SessionResponse, SessionUpdate
from ginus.errors import NotFoundError

router = APIRouter(prefix="/v1/sessions", tags=["sessions"])


@router.get("", response_model=list[SessionResponse])
def list_sessions(
    repository: SessionsDep,
    deletion_state: Literal["active", "deleting"] | None = None,
):
    return repository.list(deletion_state=deletion_state)


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(session_id: UUID, repository: SessionsDep):
    session = repository.get(str(session_id))
    if session is None:
        raise NotFoundError("session_not_found")
    return session


@router.patch("/{session_id}", response_model=SessionResponse)
def update_session(session_id: UUID, payload: SessionUpdate, repository: SessionsDep):
    session = repository.update(
        str(session_id), payload.model_dump(mode="json", exclude_unset=True)
    )
    if session is None:
        raise NotFoundError("session_not_found")
    return session


@router.delete("/{session_id}", status_code=204, response_class=Response)
async def delete_session(session_id: UUID, service: AgentServiceDep) -> Response:
    await service.delete_session(session_id)
    return Response(status_code=204)
