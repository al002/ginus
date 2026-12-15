"""Decoded application database rows. Dates and identifiers remain strings."""

from typing import Literal, NotRequired, TypedDict

AgentMode = Literal["agent", "ask", "plan"]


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
    created_at: str
    updated_at: str


class Run(TypedDict):
    session_id: str
    run_id: str
    user_message_id: str
    model: str
    agent_type: AgentMode
    status: Literal["running", "interrupted", "completed", "cancelled", "failed"]
    error_code: str | None
    created_at: str
    updated_at: str
