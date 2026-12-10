from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ginus.api.schemas import ProviderCreate, ProviderResponse, ProviderUpdate
from ginus.persistence.app_db.providers import ProviderConflict, ProviderRepository

router = APIRouter(prefix="/v1/providers", tags=["providers"])


def get_repository(request: Request) -> ProviderRepository:
    return ProviderRepository(request.app.state.app_db_path)


@router.post("", response_model=ProviderResponse, status_code=201)
def create_provider(
    payload: ProviderCreate,
    response: Response,
    request: Request,
    repository: ProviderRepository = Depends(get_repository),
):
    try:
        provider = repository.create(payload.model_dump(mode="json"))
    except ProviderConflict as error:
        raise HTTPException(status_code=409, detail=error.code) from error
    response.headers["Location"] = str(
        request.url_for("get_provider", provider_id=provider["provider_id"])
    )
    return provider


@router.get("", response_model=list[ProviderResponse])
def list_providers(repository: ProviderRepository = Depends(get_repository)):
    return repository.list()


@router.get("/{provider_id}", response_model=ProviderResponse)
def get_provider(
    provider_id: UUID,
    repository: ProviderRepository = Depends(get_repository),
):
    provider = repository.get(str(provider_id))
    if provider is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    return provider


@router.patch("/{provider_id}", response_model=ProviderResponse)
def update_provider(
    provider_id: UUID,
    payload: ProviderUpdate,
    repository: ProviderRepository = Depends(get_repository),
):
    try:
        provider = repository.update(
            str(provider_id), payload.model_dump(mode="json", exclude_unset=True)
        )
    except ProviderConflict as error:
        raise HTTPException(status_code=409, detail=error.code) from error
    if provider is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    return provider


@router.delete("/{provider_id}", status_code=204, response_class=Response)
def delete_provider(
    provider_id: UUID,
    repository: ProviderRepository = Depends(get_repository),
):
    try:
        deleted = repository.delete(str(provider_id))
    except ProviderConflict as error:
        raise HTTPException(status_code=409, detail=error.code) from error
    if not deleted:
        raise HTTPException(status_code=404, detail="provider_not_found")
    return Response(status_code=204)
