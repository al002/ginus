from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    SecretStr,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from ginus.agent.state import DisplayStatus
from ginus.services.task_schedule import TaskConfig

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def reject_control_characters(value: str) -> str:
    """Names flow into logs, JSON and Location headers; keep them printable."""
    if any(ord(character) < 0x20 or ord(character) == 0x7F for character in value):
        raise ValueError("Control characters are not allowed")
    return value


ProviderName = Annotated[
    NonEmptyString,
    StringConstraints(max_length=100),
    AfterValidator(reject_control_characters),
]


class ProviderModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        NonEmptyString,
        StringConstraints(max_length=200),
        AfterValidator(reject_control_characters),
    ]
    enabled: bool = True


def unique_models(models: list[ProviderModel]) -> list[ProviderModel]:
    if len(models) != len({model.name for model in models}):
        raise ValueError("Models must be unique")
    return models


Models = Annotated[list[ProviderModel], AfterValidator(unique_models)]


class ConfigPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Whitespace can be part of a directory name on POSIX. Do not silently
    # strip it and save a different path; native path validation handles it.
    workspace_root: Annotated[str, StringConstraints(min_length=1)]


class ConfigResponse(BaseModel):
    workspace_root: str


class CredentialsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Service names are extensible within their namespace. This endpoint does
    # not expose the provider credential namespace used by model settings.
    web_search: dict[str, str | None] | None = None


class CredentialsResponse(BaseModel):
    updated: list[str]


def _non_blank_api_key(value: SecretStr | None) -> SecretStr | None:
    if value is not None and not value.get_secret_value().strip():
        raise ValueError("API key must not be blank")
    return value


class ProviderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProviderName
    base_url: HttpUrl
    models: Models = Field(default_factory=list)
    enabled: bool = False
    api_key: SecretStr | None = None

    _validate_api_key = field_validator("api_key")(_non_blank_api_key)


class ProviderUpdate(BaseModel):
    """Partial update. ``name`` is the provider's permanent identity (it keys
    the URL and the credential file), so it is not accepted here."""

    model_config = ConfigDict(extra="forbid")

    base_url: HttpUrl | None = None
    models: Models | None = None
    enabled: bool | None = None
    api_key: SecretStr | None = None

    _validate_api_key = field_validator("api_key")(_non_blank_api_key)

    @field_validator("base_url", "models", "enabled", "api_key", mode="before")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        return self


class ProviderResponse(BaseModel):
    provider_id: UUID
    name: str
    base_url: str
    models: list[ProviderModel]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class SessionRoot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    root_id: UUID
    root_path: Annotated[str, StringConstraints(min_length=1)]
    root_identity: NonEmptyString
    state: Literal["available", "unavailable"]
    created_at: datetime

    @field_validator("root_path")
    @classmethod
    def require_absolute_path(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Root path must not contain NUL")
        if not Path(value).is_absolute():
            raise ValueError("Root path must be absolute")
        return value


class SessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: NonEmptyString | None = None
    extra_roots: list[SessionRoot] | None = None

    @field_validator("title", "extra_roots", mode="before")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value

    @field_validator("extra_roots")
    @classmethod
    def require_unique_roots(cls, roots: list[SessionRoot]) -> list[SessionRoot]:
        for field in ("root_id", "root_path", "root_identity"):
            if len(roots) != len({getattr(root, field) for root in roots}):
                raise ValueError(f"Duplicate {field}")
        return roots

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        return self


class TaskInput(TaskConfig):
    """Complete editable configuration for task creation and replacement."""


class TaskEnabled(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


class LaunchAccepted(BaseModel):
    session_id: UUID
    run_id: UUID
    user_message_id: UUID
    status: Literal["running"]


class TaskResponse(TaskConfig):
    task_id: UUID
    next_run_at: datetime | None
    last_launch_error: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator("enabled", mode="before")
    @classmethod
    def decode_enabled(cls, value: object) -> object:
        if type(value) is int and value in (0, 1):
            return bool(value)
        return value


class _SessionFields(BaseModel):
    task_id: UUID | None
    task_run_source: Literal["manual", "schedule"] | None = None
    session_id: UUID
    workspace_id: UUID
    agent_type: Literal["agent", "ask", "plan"]
    provider_id: UUID
    model: str
    title: str
    extra_roots: list[SessionRoot]
    deletion_state: Literal["active", "deleting"]
    created_at: datetime
    updated_at: datetime


class SessionResponse(_SessionFields):
    display_status: DisplayStatus | None = None


class TaskSessionSummary(_SessionFields):
    display_status: DisplayStatus


class TaskSessionPage(BaseModel):
    items: list[TaskSessionSummary]
    next_cursor: str | None
