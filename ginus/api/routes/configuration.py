from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ginus.api.schemas import ConfigPatch, ConfigResponse
from ginus.configuration import ConfigStore, ConfigStoreError, ConfigValidationError

router = APIRouter(prefix="/v1/config", tags=["configuration"])


def get_store(request: Request) -> ConfigStore:
    return ConfigStore(request.app.state.config_path)


Store = Annotated[ConfigStore, Depends(get_store)]


@router.get("", response_model=ConfigResponse)
def get_config(store: Store):
    try:
        return {"workspace_root": str(store.get_workspace_root())}
    except ConfigStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.patch("", response_model=ConfigResponse)
def update_config(payload: ConfigPatch, store: Store):
    try:
        path = store.set_workspace_root(payload.workspace_root)
    except ConfigValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except ConfigStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"workspace_root": str(path)}
