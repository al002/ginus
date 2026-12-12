import asyncio
import socket
from types import SimpleNamespace

import httpx
import pytest

from ginus.agent.budget import Limits
from ginus.tools.builtin.list_files import list_files
from ginus.tools.builtin.read_file import read_file
from ginus.tools.errors import ToolError
from ginus.tools.files import RootHandle
from ginus.tools.network import fetch_public_text
from ginus.tools.schemas import ListFilesArgs, ReadFileArgs


def test_file_tools_check_root_identity_and_paths(tmp_path):
    directory = tmp_path / "workspace"
    directory.mkdir()
    (directory / "notes").mkdir()
    (directory / "notes" / "report.txt").write_bytes("A😀\r\nZ".encode())
    root = RootHandle.open("workspace", str(directory))
    runtime = SimpleNamespace(root=lambda _: root)

    result = read_file(ReadFileArgs(path="notes/report.txt", limit=2), runtime)
    assert result["data"]["text"] == "A😀"
    assert result["source"]["path"] == "notes/report.txt"
    result = list_files(ListFilesArgs(path="notes"), runtime)
    assert result["data"]["entries"][0]["name"] == "report.txt"

    for path in ("../report.txt", str(directory / "notes" / "report.txt")):
        with pytest.raises(ToolError, match="path_outside_root"):
            read_file(ReadFileArgs(path=path), runtime)

    directory.rename(tmp_path / "previous")
    directory.mkdir()
    with pytest.raises(ToolError, match="root_identity_changed"):
        list_files(ListFilesArgs(), runtime)


def test_file_tools_refuse_symlink_components(tmp_path):
    directory = tmp_path / "workspace"
    directory.mkdir()
    (tmp_path / "report.txt").write_bytes(b"Outside the workspace")
    try:
        (directory / "link").symlink_to(tmp_path, target_is_directory=True)
    except (NotImplementedError, PermissionError):
        pytest.skip("Creating a symbolic link requires additional privileges.")
    root = RootHandle.open("workspace", str(directory))
    runtime = SimpleNamespace(root=lambda _: root)
    with pytest.raises(ToolError, match="symlink_forbidden"):
        read_file(ReadFileArgs(path="link/report.txt"), runtime)
    result = list_files(ListFilesArgs(), runtime)
    assert result["data"]["entries"][0]["type"] == "symlink"


def test_fetch_uses_original_hostname_and_validates_redirects(monkeypatch):
    async def check():
        resolutions = []
        connections = []

        async def resolve(host, port, **kwargs):
            resolutions.append((host, port))
            if host == "example.com":
                return [
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", port)),
                    (
                        socket.AF_INET6,
                        socket.SOCK_STREAM,
                        6,
                        "",
                        ("2606:4700::1111", port, 0, 0),
                    ),
                ]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

        def respond(request):
            connections.append(request.url.host)
            assert request.headers["host"] == "example.com:8443"
            if request.url.path == "/redirect":
                return httpx.Response(
                    302, headers={"Location": "https://other.example/"}
                )
            return httpx.Response(
                200, text="OK", headers={"Content-Type": "text/plain"}
            )

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            runtime = SimpleNamespace(http=http, limits=Limits())
            url = "https://example.com:8443/page"
            result = await fetch_public_text(url, runtime)
            assert result["source"]["url"] == url
            assert result["data"]["text"] == "OK"
            with pytest.raises(ToolError, match="blocked_address"):
                await fetch_public_text("https://example.com:8443/redirect", runtime)
        assert resolutions == [
            ("example.com", 8443),
            ("example.com", 8443),
            ("other.example", 443),
        ]
        assert connections == ["example.com"] * 2

    asyncio.run(check())


def test_fetch_rejects_mixed_dns_answers_before_connecting(monkeypatch):
    async def check():
        async def resolve(host, port, **kwargs):
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))
                for address in ("8.8.8.8", "127.0.0.1")
            ]

        def respond(request):
            pytest.fail("The HTTP transport must not receive this request.")

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            runtime = SimpleNamespace(http=http, limits=Limits())
            with pytest.raises(ToolError, match="blocked_address"):
                await fetch_public_text("https://example.com/", runtime)

    asyncio.run(check())
