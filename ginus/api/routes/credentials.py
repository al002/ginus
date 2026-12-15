"""Application-level credentials over the local HTTP API."""


from fastapi import APIRouter

from ginus.api.dependencies import CredentialsDep
from ginus.api.schemas import CredentialsPatch, CredentialsResponse

router = APIRouter(prefix="/v1/credentials", tags=["credentials"])


@router.patch("", response_model=CredentialsResponse)
def update_credentials(payload: CredentialsPatch, store: CredentialsDep) -> CredentialsResponse:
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
