"""Decoded application database rows. Dates and identifiers remain strings."""

from typing import Literal, NotRequired, TypedDict

AgentMode = Literal["agent", "ask", "plan"]
Frequency = Literal["daily", "weekdays", "weekly"]


class ProviderModel(TypedDict):
    name: str
    enabled: NotRequired[bool]


class Provider(TypedDict):
    provider_id: str
    name: str
    base_url: str
    enabled: int
    models: list[ProviderModel]
    created_at: str
    updated_at: str


class Workspace(TypedDict):
    workspace_id: str
    name: str
    root_path: str
    root_identity: str
    state: Literal["available", "unavailable", "archived"]
    created_at: str


class SessionRoot(TypedDict):
    root_id: str
    root_path: str
    root_identity: str
    state: Literal["available", "unavailable"]
    created_at: str


class Session(TypedDict):
    session_id: str
    workspace_id: str
    provider_id: str
    agent_type: AgentMode
    model: str
    title: str
    extra_roots: list[SessionRoot]
    deletion_state: Literal["active", "deleting"]
    task_id: str | None
    task_run_source: Literal["manual", "schedule"] | None
    created_at: str
    updated_at: str


class Task(TypedDict):
    task_id: str
    name: str
    prompt: str
    provider_id: str
    model: str
    agent_type: AgentMode
    frequency: Frequency
    weekday: int | None
    local_time: str
    timezone: str
    enabled: int
    next_run_at: str | None
    last_launch_error: str | None
    created_at: str
    updated_at: str


class RunSummary(TypedDict):
    session_id: str
    run_id: str
    status: Literal["running", "interrupted", "completed", "failed", "cancelled"]


class Run(RunSummary):
    user_message_id: str
    model: str
    agent_type: AgentMode
    error_code: str | None
    created_at: str
    updated_at: str
