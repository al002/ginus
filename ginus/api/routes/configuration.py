"""Workspace root configuration over the local HTTP API."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from ginus.api.schemas import ConfigPatch, ConfigResponse
from ginus.configuration import ConfigStore

router = APIRouter(prefix="/v1/config", tags=["configuration"])


def get_store(request: Request) -> ConfigStore:
    return ConfigStore(request.app.state.config_path)


Store = Annotated[ConfigStore, Depends(get_store)]


@router.get("", response_model=ConfigResponse)
def get_config(store: Store):
    return {"workspace_root": str(store.get_workspace_root())}


@router.patch("", response_model=ConfigResponse)
def update_config(payload: ConfigPatch, store: Store):
    return {"workspace_root": str(store.set_workspace_root(payload.workspace_root))}
