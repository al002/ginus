"""Application-level credentials over the local HTTP API."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from ginus.api.schemas import CredentialsPatch, CredentialsResponse
from ginus.credentials import CredentialStore

router = APIRouter(prefix="/v1/credentials", tags=["credentials"])


def get_store(request: Request) -> CredentialStore:
    return CredentialStore(request.app.state.credentials_path)


Store = Annotated[CredentialStore, Depends(get_store)]


@router.patch("", response_model=CredentialsResponse)
def update_credentials(payload: CredentialsPatch, store: Store) -> CredentialsResponse:
    """Update only explicitly supplied integration credentials.

    Provider credentials remain owned by the providers API. This route only
    writes credentials under integration-specific namespaces.
    """

    updated: list[str] = []
    with store.locked():
        data = store.read()
        if payload.web_search is not None:
            target = data.setdefault("web_search", {})
            for service, api_key in payload.web_search.items():
                target[service] = api_key or ""
                updated.append(f"web_search.{service}")
        if updated:
            store.write(data)
    return CredentialsResponse(updated=updated)
