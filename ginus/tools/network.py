"""Validate public HTTP destinations and read bounded text responses."""

import asyncio
import ipaddress
import re
import socket
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

import httpx

from ginus.tools.errors import ToolError, ToolResult, ok_result
from ginus.webtext import extract_text

_INVALID_URL_CHARS = re.compile(r"[\x00-\x20\x7f\\]")
_TEXT_TYPES = {"text/html", "text/plain", "application/json"}
_REDIRECTS = {301, 302, 303, 307, 308}


def validate_url(raw: str) -> tuple[str, str, int]:
    try:
        if _INVALID_URL_CHARS.search(raw):
            raise ValueError
        parts = urlsplit(raw)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError
        if parts.username is not None or parts.password is not None:
            raise ValueError
        url = httpx.URL(raw)
        port = (
            parts.port
            if parts.port is not None
            else (443 if url.scheme == "https" else 80)
        )
        if port == 0 or "%" in url.host:
            raise ValueError
    except (ValueError, httpx.InvalidURL) as error:
        raise ToolError("invalid_url") from error
    return url.scheme, url.raw_host.decode("ascii"), port


async def ensure_public(host: str, port: int) -> None:
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        _require_public(literal)
        return

    try:
        addresses = await asyncio.get_running_loop().getaddrinfo(
            host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
    except socket.gaierror as error:
        raise ToolError("dns_failed", retryable=True) from error
    if not addresses:
        raise ToolError("dns_failed", retryable=True)
    for _, _, _, _, sockaddr in addresses:
        _require_public(ipaddress.ip_address(sockaddr[0]))


def _require_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if (
        not address.is_global
        or address.is_multicast
        or address.is_reserved
        or getattr(address, "is_site_local", False)
    ):
        raise ToolError("blocked_address")


async def fetch_public_text(url: str, runtime) -> ToolResult:
    for hop in range(runtime.limits.fetch_redirects + 1):
        _, host, port = validate_url(url)
        await ensure_public(host, port)
        # HTTPX can resolve the hostname again when it connects, leaving a DNS
        # rebinding window between this validation and the connection.
        async with runtime.http.stream("GET", url, follow_redirects=False) as response:
            if response.status_code in _REDIRECTS:
                location = response.headers.get("location")
                if not location or _INVALID_URL_CHARS.search(location):
                    raise ToolError("invalid_url")
                if hop == runtime.limits.fetch_redirects:
                    break
                try:
                    url = urljoin(url, location)
                except ValueError as error:
                    raise ToolError("invalid_url") from error
                continue
            if not response.is_success:
                raise ToolError("http_status", retryable=response.status_code >= 500)
            return await _read_response(response, runtime.limits)
    raise ToolError("redirect_limit")


async def _read_response(response: httpx.Response, limits) -> ToolResult:
    mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if mime not in _TEXT_TYPES:
        raise ToolError("unsupported_content_type")
    body = bytearray()
    async for chunk in response.aiter_bytes():
        if len(body) + len(chunk) > limits.fetch_bytes:
            raise ToolError("response_too_large")
        body.extend(chunk)

    encoding = response.encoding or "utf-8"
    try:
        text = body.decode(encoding, errors="replace")
    except (LookupError, UnicodeError):
        text = body.decode("utf-8", errors="replace")

    limit = limits.max_tool_result_chars
    if mime == "text/html":
        data = extract_text(text, limit)
    else:
        data = {"title": None, "text": text[:limit], "truncated": len(text) > limit}
    final_url = str(response.url)
    return ok_result(
        data={**data, "final_url": final_url, "content_type": mime},
        source={
            "kind": "web",
            "url": final_url,
            "title": data["title"],
            "fetched_at": datetime.now(UTC).isoformat(),
        },
        truncated=data["truncated"],
    )
