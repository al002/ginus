"""Session metadata over the local HTTP API."""

import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response

from ginus.api.dependencies import AgentServiceDep, SessionsDep
from ginus.api.schemas import SessionResponse, SessionUpdate
from ginus.errors import NotFoundError

router = APIRouter(prefix="/v1/sessions", tags=["sessions"])


@router.get("")
async def list_sessions(
    repository: SessionsDep,
    service: AgentServiceDep,
    deletion_state: Literal["active", "deleting"] | None = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[SessionResponse]:
    sessions = await asyncio.to_thread(
        repository.list, deletion_state=deletion_state, limit=limit, offset=offset
    )
    summaries = await service.summarize_sessions(sessions)
    return [SessionResponse.model_validate(item) for item in summaries]


@router.get(
    "/{session_id}", response_model=SessionResponse, response_model_exclude_unset=True
)
def get_session(session_id: UUID, repository: SessionsDep):
    session = repository.get(str(session_id))
    if session is None:
        raise NotFoundError("session_not_found")
    return session


@router.patch(
    "/{session_id}", response_model=SessionResponse, response_model_exclude_unset=True
)
async def update_session(
    session_id: UUID, payload: SessionUpdate, service: AgentServiceDep
):
    return await service.update_session(
        session_id, payload.model_dump(mode="json", exclude_unset=True)
    )


@router.delete("/{session_id}", status_code=204, response_class=Response)
async def delete_session(session_id: UUID, service: AgentServiceDep) -> Response:
    await service.delete_session(session_id)
    return Response(status_code=204)
