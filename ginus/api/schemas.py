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
    StringConstraints,
    field_validator,
    model_validator,
)

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ProviderModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonEmptyString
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


class ProviderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonEmptyString
    base_url: HttpUrl
    models: Models = Field(default_factory=list)
    enabled: bool = False
    api_key: SecretStr | None = None


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonEmptyString | None = None
    base_url: HttpUrl | None = None
    models: Models | None = None
    enabled: bool | None = None
    api_key: SecretStr | None = None

    @field_validator("name", "base_url", "models", "enabled", "api_key", mode="before")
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


class SessionResponse(BaseModel):
    session_id: UUID
    workspace_id: UUID
    provider_id: UUID
    model: str
    title: str
    extra_roots: list[SessionRoot]
    deletion_state: Literal["active", "deleting"]
    created_at: datetime
    updated_at: datetime
