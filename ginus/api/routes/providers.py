"""Provider CRUD over the local HTTP API."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response

from ginus.api.schemas import ProviderCreate, ProviderResponse, ProviderUpdate
from ginus.credentials import CredentialStore
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.services.providers import ProviderService

router = APIRouter(prefix="/v1/providers", tags=["providers"])


def get_service(request: Request) -> ProviderService:
    state = request.app.state
    return ProviderService(
        ProviderRepository(state.app_db_path),
        CredentialStore(state.credentials_path),
    )


Service = Annotated[ProviderService, Depends(get_service)]


@router.post("", response_model=ProviderResponse, status_code=201)
def create_provider(
    payload: ProviderCreate,
    request: Request,
    response: Response,
    service: Service,
):
    provider = service.create(
        payload.model_dump(mode="json", exclude={"api_key"}),
        _api_key(payload),
    )
    response.headers["Location"] = _location(request, provider["name"])
    return provider


@router.get("", response_model=list[ProviderResponse])
def list_providers(service: Service):
    return service.list()


@router.get("/{provider_name:path}", response_model=ProviderResponse)
def get_provider(provider_name: str, service: Service):
    return service.get(provider_name)


@router.patch("/{provider_name:path}", response_model=ProviderResponse)
def update_provider(
    provider_name: str,
    payload: ProviderUpdate,
    service: Service,
):
    changes = payload.model_dump(mode="json", exclude_unset=True, exclude={"api_key"})
    if payload.models is not None:
        # exclude_unset omits nested defaults, which would store models without
        # their explicit "enabled" flag; dump the supplied list in full.
        changes["models"] = [model.model_dump(mode="json") for model in payload.models]
    return service.update(provider_name, changes, _api_key(payload))


@router.delete("/{provider_name:path}", status_code=204, response_class=Response)
def delete_provider(provider_name: str, service: Service):
    service.delete(provider_name)
    return Response(status_code=204)


def _api_key(payload: ProviderCreate | ProviderUpdate) -> str | None:
    return None if payload.api_key is None else payload.api_key.get_secret_value()


def _location(request: Request, name: str) -> str:
    # url_for quotes the empty path converter target on its own: build the
    # prefix and append the escaped name so slashes survive as %2F.
    return str(request.url_for("get_provider", provider_name="")) + quote(
        name, safe=""
    )
