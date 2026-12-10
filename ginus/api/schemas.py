from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    HttpUrl,
    StringConstraints,
    field_validator,
    model_validator,
)

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ProviderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonEmptyString
    base_url: HttpUrl
    model: NonEmptyString
    enabled: bool = False


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonEmptyString | None = None
    base_url: HttpUrl | None = None
    model: NonEmptyString | None = None
    enabled: bool | None = None

    @field_validator("name", "base_url", "model", "enabled", mode="before")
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
