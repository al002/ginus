from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    HttpUrl,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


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
    model: NonEmptyString
    enabled: bool = True
    api_key: SecretStr | None = None


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonEmptyString | None = None
    base_url: HttpUrl | None = None
    model: NonEmptyString | None = None
    enabled: bool | None = None
    api_key: SecretStr | None = None

    @field_validator("name", "base_url", "model", "enabled", "api_key", mode="before")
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
    model: str
    enabled: bool
    created_at: datetime
    updated_at: datetime
