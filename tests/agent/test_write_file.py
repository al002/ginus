import asyncio
import os
from copy import copy
from dataclasses import replace
from threading import Event
from types import SimpleNamespace

import httpx
import pytest

from ginus.agent.budget import Limits
from ginus.agent.events import RunEmitter
from ginus.policy import ApprovalGrant
from ginus.services.agent import AgentService
from ginus.tools.builtin.read_file import read_file
from ginus.tools.builtin.write_file import write_file
from ginus.tools.dispatcher import PolicyApprovalRequired, ToolDispatcher
from ginus.tools.errors import ToolError
from ginus.tools.files import (
    MAX_FILE_BYTES,
    RootHandle,
    WritePrecondition,
    inspect_write_target,
    relative_write_path,
)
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


def reviewed_write(args, runtime):
    root = runtime.root("workspace")
    runtime.expected = inspect_write_target(root, relative_write_path(root, args.path))
    return write_file(args, runtime)


def test_absolute_path_is_relative_to_workspace(runtime):
    workspace = runtime.root("workspace").path
    target = workspace / "notes" / "report.txt"
    target.parent.mkdir()
    result = reviewed_write(WriteFileArgs(path=str(target), content="text"), runtime)
    assert result["source"]["path"] == "notes/report.txt"
    assert target.read_text() == "text"

    outside = runtime.root("extra").path / "report.txt"
    for path in (outside, workspace / ".." / "extra" / "report.txt"):
        with pytest.raises(ToolError, match="path_outside_root"):
            reviewed_write(WriteFileArgs(path=str(path), content="text"), runtime)
    assert not outside.exists()


def test_write_utf8_and_replace_hard_link(runtime):
    directory = runtime.root("workspace").path / "notes"
    directory.mkdir()
    target = directory / "report.txt"
    outside = runtime.root("extra").path / "report.txt"
    outside.write_bytes(b"original")
    target.hardlink_to(outside)
    path = "notes/report.txt"
    for content in ("new", "你好😀\r\n", ""):
        result = reviewed_write(WriteFileArgs(path=path, content=content), runtime)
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
        reviewed_write(WriteFileArgs(path=path, content="text"), runtime)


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
            reviewed_write(WriteFileArgs(path=path, content="text"), runtime)
    assert not list(extra.iterdir())


def test_replaced_workspace(runtime):
    workspace = runtime.root("workspace").path
    workspace.rename(workspace.with_name("old"))
    workspace.mkdir()
    with pytest.raises(ToolError, match="root_identity_changed"):
        reviewed_write(WriteFileArgs(path="file", content="text"), runtime)
    assert not list(workspace.iterdir())


def test_failed_write_preserves_original(runtime, monkeypatch):
    target = runtime.root("workspace").path / "file"
    target.write_bytes(b"original")

    with pytest.raises(ToolError, match="file_too_large"):
        reviewed_write(
            WriteFileArgs(path="file", content="😀" * (MAX_FILE_BYTES // 4 + 1)),
            runtime,
        )
    with pytest.raises(ToolError, match="unsupported_binary"):
        reviewed_write(WriteFileArgs(path="file", content="\0"), runtime)
    def fail_replace(*args, **kwargs):
        raise OSError("replacement failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(ToolError, match="io_error"):
        reviewed_write(WriteFileArgs(path="file", content="new"), runtime)
    assert list(target.parent.iterdir()) == [target]
    assert target.read_bytes() == b"original"


@pytest.fixture
def dispatcher(runtime, execution_store):
    emitter = RunEmitter(None, "s", "r")
    return ToolDispatcher(
        registry=registry_for("agent"),
        roots=runtime.roots,
        limits=Limits(),
        cancel=asyncio.Event(),
        credentials=None,
        http=None,
        executions=execution_store,
        record_write=emitter.writes.record,
    ), emitter


async def approved(tool):
    call = {
        "name": "write_file",
        "arguments": {"path": "a", "content": "你好😀\r\n"},
        "session_id": "s",
        "run_id": "r",
        "tool_call_id": "id",
        "execution_scope": "first",
    }
    with pytest.raises(PolicyApprovalRequired) as pending:
        await tool.execute(**call)
    decision = pending.value.decision
    call["approval"] = ApprovalGrant(
        "grant", "s", "r", "id", decision.request_digest, decision.approval.expires_at
    )
    call["expected"] = WritePrecondition(
        **pending.value.request.capabilities[0].facts["precondition"]
    )
    return call


def test_review_binding(dispatcher):
    tool, _ = dispatcher

    async def check():
        call = await approved(tool)
        for change in (
            {"execution_scope": "next"},
            {"arguments": {"path": "a", "content": "different"}},
            {"expected": replace(call["expected"], parent_identity="other")},
        ):
            result = await tool.execute(**(call | change))
            assert result["error"]["code"] == "approval_stale"
        fresh = call | {
            "run_id": "next-run",
            "execution_scope": "new-call",
            "approval": None,
            "expected": None,
        }
        with pytest.raises(PolicyApprovalRequired):
            await tool.execute(**fresh)
        tool.roots.pop("workspace")
        assert (await tool.execute(**call))["error"]["code"] == "approval_stale"

    asyncio.run(check())


@pytest.mark.parametrize("stop", ["before", "after", None])
def test_single_commit_and_cancellation(dispatcher, stop):
    tool, emitter = dispatcher
    target = tool.root("workspace").path / "a"
    entered, release = Event(), Event()
    calls = []

    def write(args, runtime):
        calls.append(args)
        if stop == "after":
            result = write_file(args, runtime)
        entered.set()
        assert release.wait(5)
        return result if stop == "after" else write_file(args, runtime)

    tool.registry["write_file"] = replace(tool.registry["write_file"], impl=write)

    async def check():
        call = await approved(tool)
        task = asyncio.create_task(tool.execute(**call))
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            observer = copy(tool)
            observer.record_write = None
            duplicate = await observer.execute(**call)
            assert duplicate["error"]["code"] == "tool_outcome_unknown"
            if stop:
                tool.cancel.set()
                task.cancel()
        finally:
            release.set()
        if stop:
            with pytest.raises(asyncio.CancelledError):
                await task
            tool.cancel.clear()
        else:
            assert (await task)["ok"]
        stopped = AgentService._cancelled_result(emitter)
        assert stopped["status"] == "cancelled"
        saved = await tool.execute(**call)
        if stop == "before":
            assert saved["error"]["code"] == "write_aborted"
            assert not target.exists()
        else:
            assert saved["ok"]
            assert target.read_bytes() == call["arguments"]["content"].encode()
            assert saved["source"]["sha256"] in stopped["text"]
        mismatch = await tool.execute(
            **(call | {"arguments": {"path": "new", "content": "other"}})
        )
        assert mismatch["error"]["code"] == "tool_execution_mismatch"
        assert len(calls) == 1

    asyncio.run(check())


def test_atomic_replace_wins_race_without_leaking_temporary(runtime, monkeypatch):
    target = runtime.root("workspace").path / "a"
    replace = os.replace

    def compete(*args, **kwargs):
        target.write_bytes(b"external")
        replace(*args, **kwargs)

    monkeypatch.setattr(os, "replace", compete)
    reviewed_write(WriteFileArgs(path="a", content="mine"), runtime)
    assert list(target.parent.iterdir()) == [target]
    assert target.read_bytes() == b"mine"


@pytest.mark.parametrize("outcome", ["before", "after", "unknown"])
def test_timeout_drains_worker_before_return(dispatcher, outcome):
    tool, emitter = dispatcher
    entered, release = Event(), Event()

    def slow(args, runtime):
        result = write_file(args, runtime) if outcome == "after" else None
        entered.set()
        assert release.wait(5)
        if outcome == "unknown":
            raise OSError("outcome unclear")
        return result if outcome == "after" else write_file(args, runtime)

    tool.registry["write_file"] = replace(tool.registry["write_file"], impl=slow)
    tool.limits = replace(tool.limits, tool_timeout_s=0.03)

    async def check():
        call = await approved(tool)
        task = asyncio.create_task(tool.execute(**call))
        assert await asyncio.to_thread(entered.wait, 5)
        await asyncio.sleep(0.05)
        assert not task.done()
        release.set()
        with pytest.raises(TimeoutError):
            await task
        saved = await tool.execute(**call)
        target = tool.root("workspace").path / "a"
        if outcome == "before":
            assert saved["error"]["code"] == "write_aborted"
            assert not target.exists()
            assert not emitter.writes.sources
        elif outcome == "after":
            assert saved["ok"]
            assert target.read_bytes() == call["arguments"]["content"].encode()
            assert emitter.writes.sources == [saved["source"]]
        else:
            assert saved["error"]["code"] == "tool_outcome_unknown"
            assert not target.exists()
            assert emitter.writes.unknown

    asyncio.run(check())
