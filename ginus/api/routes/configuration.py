"""Workspace root configuration over the local HTTP API."""


from fastapi import APIRouter

from ginus.api.dependencies import ConfigDep
from ginus.api.schemas import ConfigPatch, ConfigResponse

router = APIRouter(prefix="/v1/config", tags=["configuration"])


@router.get("", response_model=ConfigResponse)
def get_config(store: ConfigDep):
    return {"workspace_root": str(store.get_workspace_root())}


@router.patch("", response_model=ConfigResponse)
def update_config(payload: ConfigPatch, store: ConfigDep):
    return {"workspace_root": str(store.set_workspace_root(payload.workspace_root))}
