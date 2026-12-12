"""Application storage bootstrap: schema migration and checkpoint store."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph

from ginus.persistence.database import write_transaction
from ginus.persistence.migrations import apply_migrations


def bootstrap_database(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with write_transaction(database_path, create=True) as connection:
        apply_migrations(connection)


@asynccontextmanager
async def open_checkpointer(database_path: Path):
    database_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    async with AsyncSqliteSaver.from_conn_string(str(database_path)) as saver:
        await saver.setup()
        await _verify_checkpoint_roundtrip(saver)
        yield saver


class _ProbeState(TypedDict):
    value: str


async def _verify_checkpoint_roundtrip(saver: AsyncSqliteSaver) -> None:
    """Fail startup if the checkpoint store cannot durably round-trip state."""
    builder = StateGraph(_ProbeState)
    builder.add_node("probe", lambda state: {"value": state["value"]})
    builder.add_edge(START, "probe")
    builder.add_edge("probe", END)
    graph = builder.compile(checkpointer=saver)
    thread_id = "startup-" + str(uuid4())
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    await graph.ainvoke({"value": "ok"}, config, durability="sync")
    snapshot = await graph.aget_state(config)
    await saver.adelete_thread(thread_id)
    if snapshot.values.get("value") != "ok":
        raise RuntimeError("Checkpoint read/write probe failed")


async def reconcile(self) -> None:
    # 1) 修复所有会话的尾部半行
    for session_id in await asyncio.to_thread(self.conversations.session_ids):
        await asyncio.to_thread(self.conversations.repair_tail, session_id)

    # 2) 为"最后一条是 user 且没有 run 行"的 turn 补建 interrupted run
    #    覆盖崩溃发生在 append_user 与 runs.create 之间的窗口
    sessions = {s["session_id"]: s for s in await asyncio.to_thread(self.sessions.list)}
    for session_id in await asyncio.to_thread(self.conversations.session_ids):
        session = sessions.get(session_id)
        if session is None:
            continue  # 元数据已删除，留给会话清理流程
        tail = await asyncio.to_thread(self.conversations.tail, session_id)
        if tail is None or tail["role"] != "user":
            continue
        if await asyncio.to_thread(
            self.runs.get_by_message_id, session_id, tail["message_id"]
        ):
            continue
        await asyncio.to_thread(
            self.runs.recover_row,
            session_id=session_id,
            user_message_id=tail["message_id"],
            model=session["model"],
            agent_type=session["agent_type"],
        )

    # 3) 上次退出时仍在 running 的 run：已提交的转 completed，其余转 interrupted
    for run in await asyncio.to_thread(self.runs.list_by_status, "running"):
        if await asyncio.to_thread(
            self.conversations.has_assistant, run["session_id"], run["run_id"]
        ):
            await asyncio.to_thread(self.runs.finish, run["run_id"], "completed")
        else:
            await asyncio.to_thread(self.runs.mark_interrupted, run["run_id"])

    # 4) 清理终态 run 的 checkpoint
    for status in ("completed", "failed", "cancelled"):
        for run in await asyncio.to_thread(self.runs.list_by_status, status):
            await self.saver.adelete_thread(run["run_id"])
