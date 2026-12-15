import asyncio
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from ginus.agent.budget import Limits
from ginus.agent.graph import build_graph
from ginus.agent.nodes.finalize import terminal_result
from ginus.agent.runtime import RunContext
from ginus.agent.state import initial_state
from ginus.persistence.conversations import ConversationStore
from ginus.services.agent import AgentService


def test_publish_failure_replays_saved_result(tmp_path, monkeypatch):
    async def check():
        sid, rid = uuid4(), uuid4()
        store = ConversationStore(tmp_path)
        user = store.append_user(str(sid), text="Current question", agent_type="ask")
        row = {
            "session_id": str(sid),
            "run_id": str(rid),
            "user_message_id": user["message_id"],
            "status": "running",
        }
        session = {"session_id": str(sid), "workspace_id": "ws", "agent_type": "ask"}
        calls = []

        async def invoke(messages):
            calls.append(messages)
            return AIMessage(content="Saved answer")

        @asynccontextmanager
        async def factory_run(**kwargs):
            yield RunContext(
                model=SimpleNamespace(ainvoke=invoke),
                dispatcher=None,
                emitter=kwargs["emitter"],
                cancel=kwargs["cancel"],
                deadline=time.monotonic() + 60,
                limits=Limits(),
                fingerprint="test",
                roots={},
            )

        def finish(run_id, status, error_code=None):
            row.update(status=status, error_code=error_code)

        def claim_resume(run_id):
            row["status"] = "running"
            return dict(row)

        saver = InMemorySaver()
        graph = build_graph(saver)
        service = AgentService(
            graph=graph,
            saver=saver,
            hub=SimpleNamespace(emit=lambda *_: None),
            conversations=store,
            runs=SimpleNamespace(
                get=lambda _: dict(row),
                get_by_message_id=lambda *_: dict(row),
                list_by_status=lambda status: (
                    [dict(row)] if row["status"] == status else []
                ),
                finish=finish,
                mark_interrupted=lambda _: row.update(status="interrupted"),
                claim_resume=claim_resume,
            ),
            sessions=SimpleNamespace(get=lambda _: session, list=lambda: [session]),
            workspaces=SimpleNamespace(get=lambda _: {"root_path": str(tmp_path)}),
            factory=SimpleNamespace(run=factory_run),
            limits=Limits(),
        )

        def fail_append(*args, **kwargs):
            raise OSError("Simulated disk failure")

        service._cancel[str(rid)] = asyncio.Event()
        with monkeypatch.context() as patch:
            patch.setattr(store, "append_assistant", fail_append)
            await service._execute(session, dict(row))
        assert row["status"] == "interrupted"
        await service.reconcile()
        assert row["status"] == "interrupted"
        await service.resume(session_id=sid, run_id=rid)
        await service._tasks[str(sid)]
        assert row["status"] == "completed"
        assert len(calls) == 1
        assert store.assistant_record(str(sid), str(rid))["content"] == [
            {"type": "text", "text": "Saved answer"}
        ]

    asyncio.run(asyncio.wait_for(check(), timeout=5))


def test_terminal_failure_only_uses_assistant_text_from_current_turn():
    state = initial_state(
        session_id="s",
        run_id="r",
        agent_type="ask",
        fingerprint="f",
        system_prompt="",
        history=[AIMessage(content="Old answer")],
        text="New question",
    )
    assert terminal_result(state, "failed", "provider_timeout")["status"] == "failed"
    state.messages += [
        AIMessage(content="Current answer"),
        ToolMessage(content="Tool output", tool_call_id="call"),
    ]
    result = terminal_result(state, "failed", "provider_timeout")
    assert result["status"] == "partial"
    assert result["text"] == "Current answer"
