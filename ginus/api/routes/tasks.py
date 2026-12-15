"""Task configuration and launch endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from ginus.api.dependencies import TaskServiceDep
from ginus.api.schemas import (
    LaunchAccepted,
    TaskEnabled,
    TaskInput,
    TaskResponse,
    TaskSessionPage,
)

router = APIRouter(prefix="/v1/tasks", tags=["tasks"])


@router.get("")
def list_tasks(service: TaskServiceDep) -> list[TaskResponse]:
    tasks = service.list_tasks()
    return [TaskResponse.model_validate(task) for task in tasks]


@router.post("", status_code=201)
async def create_task(payload: TaskInput, service: TaskServiceDep) -> TaskResponse:
    task = await service.create(payload)
    return TaskResponse.model_validate(task)


@router.get("/{task_id}")
def get_task(task_id: UUID, service: TaskServiceDep) -> TaskResponse:
    task = service.get_task(task_id)
    return TaskResponse.model_validate(task)


@router.put("/{task_id}")
async def replace_task(
    task_id: UUID, payload: TaskInput, service: TaskServiceDep
) -> TaskResponse:
    task = await service.replace(task_id, payload)
    return TaskResponse.model_validate(task)


@router.patch("/{task_id}/enabled")
async def set_task_enabled(
    task_id: UUID, payload: TaskEnabled, service: TaskServiceDep
) -> TaskResponse:
    task = await service.set_enabled(task_id, payload.enabled)
    return TaskResponse.model_validate(task)


@router.delete("/{task_id}", status_code=204, response_class=Response)
async def delete_task(task_id: UUID, service: TaskServiceDep) -> Response:
    await service.delete(task_id)
    return Response(status_code=204)


@router.post("/{task_id}/run", status_code=202)
async def run_task(task_id: UUID, service: TaskServiceDep) -> LaunchAccepted:
    result = await service.run_now(task_id)
    return LaunchAccepted.model_validate(result)


@router.get("/{task_id}/sessions")
async def task_sessions(
    task_id: UUID,
    service: TaskServiceDep,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> TaskSessionPage:
    result = await service.history(task_id, cursor=cursor, limit=limit)
    return TaskSessionPage.model_validate(result)
