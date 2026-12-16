import asyncio
import json
import time
from unittest.mock import AsyncMock, Mock

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from ginus.agent.budget import Limits
from ginus.agent.graph import build_graph
from ginus.agent.runtime import RunContext
from ginus.agent.state import initial_state
from ginus.tools.dispatcher import ToolDispatcher
from ginus.tools.files import RootHandle
from ginus.tools.registry import registry_for


def write(key, path, content):
    return {"id": key, "name": "write_file", "args": {"path": path, "content": content}}


def runner(tmp_path, execution_store, *batches):
    graph = build_graph(InMemorySaver())
    roots = {"workspace": RootHandle.open("workspace", str(tmp_path))}
    limits = Limits(max_tool_calls=10)
    cancel = asyncio.Event()
    model = Mock(spec=["ainvoke"])
    model.ainvoke = AsyncMock(
        side_effect=[
            *(AIMessage(content="", tool_calls=batch) for batch in batches),
            AIMessage(content="已处理"),
        ]
    )
    dispatcher = ToolDispatcher(
        registry=registry_for("agent"),
        roots=roots,
        limits=limits,
        http=None,
        credentials=None,
        cancel=cancel,
        executions=execution_store,
    )
    context = RunContext(
        model, dispatcher, Mock(), cancel, time.monotonic() + 30, limits, "f", roots
    )

    async def run(decision=None):
        state = (
            Command(resume=decision)
            if decision
            else initial_state(
                session_id="s",
                run_id="r",
                agent_type="agent",
                fingerprint="f",
                system_prompt="",
                history=[],
                text="写入文件",
            )
        )
        return await graph.ainvoke(
            state,
            {"configurable": {"thread_id": "r"}},
            context=context,
            durability="sync",
        )

    return run, model


def test_reject_continues_independent_calls_and_blocks_retry(tmp_path, execution_store):
    async def check():
        (tmp_path / "b").write_text("original")
        run, model = runner(
            tmp_path,
            execution_store,
            [
                write("a", "a", "A"),
                write("b", "b", "B"),
                {"id": "read", "name": "read_file", "args": {"path": "./b"}},
                write("c", "c", "C"),
                {"id": "list", "name": "list_files", "args": {}},
            ],
            [write("retry", "./b", "B")],
        )
        first = await run()
        assert first["__interrupt__"][0].value["preview"]["operation"] == "create"
        second = await run("approve")
        assert second["__interrupt__"][0].value["preview"]["operation"] == "replace"
        assert (tmp_path / "a").read_text() == "A"
        third = await run("reject")
        assert third["__interrupt__"][0].value["tool_call_id"] == "c"
        final = await run("approve")
        assert final["result"]["text"] == "已处理"
        assert (tmp_path / "b").read_text() == "original"
        assert (tmp_path / "c").read_text() == "C"
        messages = [
            m for m in model.ainvoke.call_args.args[0] if isinstance(m, ToolMessage)
        ]
        assert [m.tool_call_id for m in messages] == [
            "a",
            "b",
            "read",
            "c",
            "list",
            "retry",
        ]
        assert [m.status for m in messages] == [
            "success",
            "error",
            "error",
            "success",
            "success",
            "error",
        ]
        for m in (messages[1], messages[-1]):
            error = json.loads(m.content)["error"]
            assert error["code"] == "approval_rejected" and not error["retryable"]
        assert json.loads(messages[2].content)["error"]["code"] == "dependency_skipped"
        assert final["usage"]["tool_calls"] == 6

    asyncio.run(check())


def test_reviewed_create_can_overwrite_new_file(tmp_path, execution_store):
    async def check():
        run, model = runner(tmp_path, execution_store, [write("a", "a", "好" * 2001)])
        pending = await run()
        preview = pending["__interrupt__"][0].value["preview"]
        assert preview["bytes"] == 6003
        assert preview["text"] == "好" * 2001
        (tmp_path / "a").write_text("external")
        await run("approve")
        assert (tmp_path / "a").read_text() == "好" * 2001
        result = model.ainvoke.call_args.args[0][-1]
        assert json.loads(result.content)["ok"] is True

    asyncio.run(check())


def test_nested_directories_created_only_after_approval(tmp_path, execution_store):
    async def check():
        run, _ = runner(
            tmp_path,
            execution_store,
            [
                write("a", "declined/sub/a.txt", "A"),
                write("b", "reports/sub/b.txt", "B"),
            ],
        )
        first = await run()
        assert first["__interrupt__"][0].value["target"]["path"] == "declined/sub/a.txt"
        assert not list(tmp_path.iterdir())
        second = await run("reject")
        assert second["__interrupt__"][0].value["target"]["path"] == "reports/sub/b.txt"
        assert not list(tmp_path.iterdir())
        await run("approve")
        assert not (tmp_path / "declined").exists()
        assert (tmp_path / "reports/sub/b.txt").read_text() == "B"

    asyncio.run(check())


def test_invalid_content_never_pauses(tmp_path, execution_store):
    async def check():
        run, _ = runner(
            tmp_path,
            execution_store,
            [
                write("nul", "missing/a", "a\0b"),
                write("size", "missing/b", "文" * (4 * 1024 * 1024 // 3 + 1)),
            ],
        )
        result = await run()
        assert not result.get("__interrupt__")
        assert not list(tmp_path.iterdir())
        messages = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert [json.loads(m.content)["error"]["code"] for m in messages] == [
            "unsupported_binary",
            "file_too_large",
        ]

    asyncio.run(check())


def test_ordered_calls_and_version_change(tmp_path, execution_store):
    async def check():
        (tmp_path / "source").write_text("source")
        run, _ = runner(
            tmp_path,
            execution_store,
            [
                {"id": "read", "name": "read_file", "args": {"path": "source"}},
                write("a", "a", "A"),
                write("b", "source", "B"),
            ],
        )
        first = await run()
        assert first["usage"]["tool_calls"] == 1
        assert first["pending_approval"]["tool_call_id"] == "a"
        assert not (tmp_path / "a").exists()
        second = await run("approve")
        assert second["usage"]["tool_calls"] == 2
        assert second["pending_approval"]["tool_call_id"] == "b"
        assert (
            second["pending_approval"]["execution_scope"]
            == first["pending_tool_calls"][1]["execution_scope"]
        )
        assert (tmp_path / "a").read_text() == "A"
        (tmp_path / "source").write_text("edited")
        final = await run("approve")
        messages = [m for m in final["messages"] if isinstance(m, ToolMessage)]
        assert [m.tool_call_id for m in messages] == ["read", "a", "b"]
        assert json.loads(messages[-1].content)["ok"] is True
        assert (tmp_path / "source").read_text() == "B"

    asyncio.run(check())


def test_unknown_stops_batch(tmp_path, execution_store, monkeypatch):
    from dataclasses import replace

    from ginus.persistence.database import read_connection
    from ginus.tools.registry import REGISTRY

    impl = Mock(side_effect=OSError("unconfirmed"))
    monkeypatch.setitem(
        REGISTRY, "write_file", replace(REGISTRY["write_file"], impl=impl)
    )

    async def check():
        run, model = runner(
            tmp_path, execution_store, [write("a", "a", "A"), write("b", "b", "B")]
        )
        await run()
        final = await run("approve")
        assert not final.get("__interrupt__")
        assert final["result"]["status"] == "failed"
        assert final["result"]["error"]["code"] == "tool_outcome_unknown"
        assert "检查目标文件" in final["result"]["text"]
        assert model.ainvoke.await_count == 1
        impl.assert_called_once()
        assert not list(tmp_path.iterdir())

    asyncio.run(check())
    with read_connection(execution_store.database_path) as db:
        assert [row[0] for row in db.execute("SELECT result FROM tool_executions")] == [
            None
        ]
