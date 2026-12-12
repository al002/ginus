"""Authentication for the loopback sidecar API.

The browser page and the WebSocket both prove the same two things: the request
reached the loopback address the server bound (Host header and port), and it
came from the desktop shell (Origin). Protected routes additionally require the
Bearer token in HTTP, which the WebSocket carries as a subprotocol. HTTP and
WebSocket checks share the same origin expression so they cannot drift.
"""

import os
import re
import secrets

from fastapi import HTTPException, Request, WebSocket

TOKEN_PATTERN = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
ALLOWED_ORIGIN_RE = re.compile(
    r"^(tauri://localhost"
    r"|https?://localhost(:\d+)?"
    r"|https?://127\.0\.0\.1(:\d+)?"
    r"|https?://tauri\.localhost)$"
)
WS_PROTOCOL = "ginus.v1"


def load_api_token() -> bytes:
    token = os.environ.get("GINUS_API_TOKEN")
    if not token:
        raise RuntimeError("GINUS_API_TOKEN is required")
    if not TOKEN_PATTERN.fullmatch(token):
        raise RuntimeError(
            "GINUS_API_TOKEN must contain only WebSocket token characters"
        )
    return token.encode("utf-8")


class LocalGuard:
    """Rejects requests that did not come from the desktop shell on loopback."""

    def __init__(self, port: int, token: bytes):
        self.port = port
        self.token = token

    def require_http(self, request: Request) -> None:
        if request.headers.get("host") != f"127.0.0.1:{self.port}":
            raise HTTPException(status_code=403, detail="host_not_allowed")
        origin = request.headers.get("origin")
        if origin is None or not ALLOWED_ORIGIN_RE.fullmatch(origin):
            raise HTTPException(status_code=403, detail="origin_not_allowed")

    def authenticate_websocket(self, websocket: WebSocket) -> bool:
        """Check Host, Origin and the ``ginus.v1``/``auth.<token>`` subprotocols."""
        if websocket.headers.get("host") != f"127.0.0.1:{self.port}":
            return False
        if not ALLOWED_ORIGIN_RE.fullmatch(websocket.headers.get("origin") or ""):
            return False
        protocols = websocket.scope.get("subprotocols", [])
        credentials = [value[5:] for value in protocols if value.startswith("auth.")]
        return (
            protocols.count(WS_PROTOCOL) == 1
            and len(credentials) == 1
            and secrets.compare_digest(credentials[0].encode("utf-8"), self.token)
        )
