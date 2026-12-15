import asyncio
import os
from types import SimpleNamespace

import httpx
import pytest

from ginus.agent.budget import Limits
from ginus.tools.builtin.read_file import read_file
from ginus.tools.builtin.write_file import write_file
from ginus.tools.dispatcher import PolicyApprovalRequired, ToolDispatcher
from ginus.tools.errors import ToolError
from ginus.tools.files import MAX_FILE_BYTES, RootHandle
from ginus.tools.registry import registry_for, tool_schemas
from ginus.tools.schemas import ReadFileArgs, WriteFileArgs


@pytest.fixture
def runtime(tmp_path):
    roots = {}
    for name in ("workspace", "extra"):
        directory = tmp_path / name
        directory.mkdir()
        roots[name] = RootHandle.open(name, str(directory))
    return SimpleNamespace(root=roots.__getitem__, roots=roots)


def test_write_file_dispatch_and_scope(runtime):
    async def check():
        async with httpx.AsyncClient(trust_env=False) as http:
            for mode in ("ask", "plan", "agent"):
                registry = registry_for(mode)
                names = {item["function"]["name"] for item in tool_schemas(registry)}
                assert ("write_file" in names) == (mode == "agent")
                dispatcher = ToolDispatcher(
                    registry=registry,
                    roots=runtime.roots,
                    http=http,
                    limits=Limits(),
                    cancel=asyncio.Event(),
                    credentials=None,
                )
                args = {"path": "file.txt", "content": "hello"}
                if mode == "agent":
                    with pytest.raises(PolicyApprovalRequired):
                        await dispatcher.execute(name="write_file", arguments=args)
                else:
                    result = await dispatcher.execute(name="write_file", arguments=args)
                    assert result["error"]["code"] == "unknown_tool"
            result = await dispatcher.execute(
                name="write_file", arguments={**args, "root_id": "extra"}
            )
            assert result["error"]["code"] == "invalid_arguments"

    asyncio.run(check())
    assert not (runtime.root("workspace").path / "file.txt").exists()
    assert not list(runtime.root("extra").path.iterdir())


def test_absolute_path_is_relative_to_workspace(runtime):
    workspace = runtime.root("workspace").path
    target = workspace / "notes" / "report.txt"
    target.parent.mkdir()
    result = write_file(WriteFileArgs(path=str(target), content="text"), runtime)
    assert result["source"]["path"] == "notes/report.txt"
    assert target.read_text() == "text"

    outside = runtime.root("extra").path / "report.txt"
    for path in (outside, workspace / ".." / "extra" / "report.txt"):
        with pytest.raises(ToolError, match="path_outside_root"):
            write_file(WriteFileArgs(path=str(path), content="text"), runtime)
    assert not outside.exists()


def test_write_utf8_and_replace_hard_link(runtime):
    directory = runtime.root("workspace").path / "notes"
    directory.mkdir()
    target = directory / "report.txt"
    outside = runtime.root("extra").path / "report.txt"
    outside.write_bytes(b"original")
    target.hardlink_to(outside)
    path = "notes/report.txt"
    for content in ("你好😀\r\n", ""):
        result = write_file(WriteFileArgs(path=path, content=content), runtime)
        assert target.read_bytes() == content.encode()
        assert result["data"]["bytes_written"] == len(content.encode())
        assert result["source"] == read_file(ReadFileArgs(path=path), runtime)["source"]
        assert outside.read_bytes() == b"original"


@pytest.mark.parametrize(
    "path, code",
    [
        ("../extra/file", "path_outside_root"),
        (r"..\extra\file", "path_outside_root"),
        (r"C:\file", "path_outside_root"),
        ("/file", "path_outside_root"),
        (".", "invalid_path"),
        ("bad\0name", "invalid_path"),
        ("blocked/file", "not_directory"),
        ("notes", "not_regular_file"),
    ],
)
def test_invalid_destination(runtime, path, code):
    (runtime.root("workspace").path / "notes").mkdir()
    (runtime.root("workspace").path / "blocked").write_text("file")
    with pytest.raises(ToolError, match=code):
        write_file(WriteFileArgs(path=path, content="text"), runtime)


def test_refuse_symlinks(runtime):
    workspace = runtime.root("workspace").path
    extra = runtime.root("extra").path
    try:
        (workspace / "link").symlink_to(extra, target_is_directory=True)
        (workspace / "file").symlink_to(extra / "file")
    except (NotImplementedError, PermissionError):
        pytest.skip("Cannot create symbolic links")
    for path in ("link/file", "link/new/file", "file"):
        with pytest.raises(ToolError, match="symlink_forbidden"):
            write_file(WriteFileArgs(path=path, content="text"), runtime)
    assert not list(extra.iterdir())


def test_replaced_workspace(runtime):
    workspace = runtime.root("workspace").path
    workspace.rename(workspace.with_name("old"))
    workspace.mkdir()
    with pytest.raises(ToolError, match="root_identity_changed"):
        write_file(WriteFileArgs(path="file", content="text"), runtime)
    assert not list(workspace.iterdir())


def test_failed_write_preserves_original(runtime, monkeypatch):
    target = runtime.root("workspace").path / "file"
    target.write_bytes(b"original")

    def fail(*args, **kwargs):
        raise OSError("replacement failed")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="replacement failed"):
        write_file(WriteFileArgs(path="file", content="new"), runtime)
    with pytest.raises(ToolError, match="file_too_large"):
        write_file(WriteFileArgs(path="file", content="😀" * (MAX_FILE_BYTES // 4 + 1)), runtime)
    with pytest.raises(ToolError, match="unsupported_binary"):
        write_file(WriteFileArgs(path="file", content="\0"), runtime)
    assert list(target.parent.iterdir()) == [target]
    assert target.read_bytes() == b"original"
