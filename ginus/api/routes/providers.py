#
# export GINUS_API_TOKEN="your-sidecar-token"
# uv run python -m ginus --app-data ~/.local/share/dev.ginus.desktop
# export GINUS_API_TOKEN="your-sidecar-token"
#
# uv run python scripts/seed_api.py create \
#   --name openai --base-url https://openrouter.ai/api/v1 \
#   --enabled \
#   --models '[{"name":"openai/gpt-5.4-nano","enabled":true}]' \
#   --api-key "your-provider-api-key"
#
# uv run python scripts/seed_api.py update openai \
#   --api-key "your-new-api-key"
#
# uv run python scripts/seed_api.py get openai
# uv run python scripts/seed_api.py delete openai

from typing import Annotated
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ginus.api.schemas import ProviderCreate, ProviderResponse, ProviderUpdate
from ginus.persistence.app_db.providers import ProviderConflict, ProviderRepository
from ginus.providers.credentials import (
    CredentialStore,
    CredentialStoreError,
    credentials_path,
)

router = APIRouter(prefix="/v1/providers", tags=["providers"])


def get_repository(request: Request) -> ProviderRepository:
    return ProviderRepository(request.app.state.app_db_path)


Repository = Annotated[ProviderRepository, Depends(get_repository)]


@router.post("", response_model=ProviderResponse, status_code=201)
def create_provider(
    payload: ProviderCreate,
    response: Response,
    request: Request,
    repository: Repository,
):
    try:
        values = payload.model_dump(mode="json", exclude={"api_key"})
        store = CredentialStore(credentials_path())
        with store.locked():
            if payload.api_key is None:
                provider = repository.create(values)
            else:
                if any(item["name"] == values["name"] for item in repository.list()):
                    raise ProviderConflict("provider_name_conflict")
                data = store.read()
                old_key = data["providers"].get(values["name"])
                data["providers"][values["name"]] = payload.api_key.get_secret_value()
                store.write(data)
                try:
                    provider = repository.create(values)
                except Exception:
                    if old_key is None:
                        data["providers"].pop(values["name"], None)
                    else:
                        data["providers"][values["name"]] = old_key
                    store.write(data)
                    raise
    except ProviderConflict as error:
        raise HTTPException(status_code=409, detail=error.code) from error
    except CredentialStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    response.headers["Location"] = str(
        request.url_for("get_provider", provider_name="")
    ) + quote(provider["name"], safe="")
    return provider


@router.get("", response_model=list[ProviderResponse])
def list_providers(repository: Repository):
    return repository.list()


@router.get("/{provider_name:path}", response_model=ProviderResponse)
def get_provider(
    provider_name: str,
    repository: Repository,
):
    provider = repository.get_by_name(provider_name)
    if provider is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    return provider


@router.patch("/{provider_name:path}", response_model=ProviderResponse)
def update_provider(
    provider_name: str,
    payload: ProviderUpdate,
    repository: Repository,
):
    try:
        changes = payload.model_dump(
            mode="json", exclude_unset=True, exclude={"api_key"}
        )
        if payload.models is not None:
            changes["models"] = [
                model.model_dump(mode="json") for model in payload.models
            ]
        store = CredentialStore(credentials_path())
        with store.locked():
            current = repository.get_by_name(provider_name)
            if current is None:
                raise HTTPException(status_code=404, detail="provider_not_found")
            name = changes.get("name", current["name"])
            renaming = name != current["name"]
            if renaming and any(item["name"] == name for item in repository.list()):
                raise ProviderConflict("provider_name_conflict")
            data = store.read()
            previous = data["providers"].get(name)
            if payload.api_key is not None:
                data["providers"][name] = payload.api_key.get_secret_value()
            if renaming and changes.get("enabled", current["enabled"]):
                host = urlparse(changes.get("base_url", current["base_url"])).hostname
                if host not in ("localhost", "127.0.0.1", "::1") and not data[
                    "providers"
                ].get(name):
                    raise ProviderConflict("credential_missing")
            if payload.api_key is not None:
                store.write(data)
            try:
                provider = repository.update(current["provider_id"], changes)
            except Exception:
                if payload.api_key is not None:
                    if previous is None:
                        data["providers"].pop(name, None)
                    else:
                        data["providers"][name] = previous
                    store.write(data)
                raise
            if renaming and current["name"] in data["providers"]:
                del data["providers"][current["name"]]
                store.write(data)
    except ProviderConflict as error:
        raise HTTPException(status_code=409, detail=error.code) from error
    except CredentialStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if provider is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    return provider


@router.delete("/{provider_name:path}", status_code=204, response_class=Response)
def delete_provider(
    provider_name: str,
    repository: Repository,
):
    try:
        store = CredentialStore(credentials_path())
        with store.locked():
            current = repository.get_by_name(provider_name)
            if current is None:
                raise HTTPException(status_code=404, detail="provider_not_found")
            provider_id = current["provider_id"]
            provider = repository.prepare_delete(provider_id)
            if provider is None:
                raise HTTPException(status_code=404, detail="provider_not_found")
            data = store.read()
            if provider["name"] in data["providers"]:
                del data["providers"][provider["name"]]
                store.write(data)
            deleted = repository.delete(provider_id)
    except ProviderConflict as error:
        raise HTTPException(status_code=409, detail=error.code) from error
    except CredentialStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if not deleted:
        raise HTTPException(status_code=404, detail="provider_not_found")
    return Response(status_code=204)
