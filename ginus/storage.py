"""Application storage bootstrap: schema migration and checkpoint store."""

import os
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph

from ginus.persistence.database import write_transaction
from ginus.persistence.migrations import apply_migrations


@contextmanager
def instance_lock(app_data: Path):
    directory = app_data.resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (directory / ".ginus.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError) as error:
            raise RuntimeError("app_data_in_use") from error
        yield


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


@dataclass
class _ProbeState:
    value: str


async def _verify_checkpoint_roundtrip(saver: AsyncSqliteSaver) -> None:
    """Fail startup if the checkpoint store cannot durably round-trip state."""
    builder = StateGraph(_ProbeState)
    builder.add_node("probe", lambda state: {"value": state.value})
    builder.add_edge(START, "probe")
    builder.add_edge("probe", END)
    graph = builder.compile(checkpointer=saver)
    thread_id = "startup-" + str(uuid4())
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    await graph.ainvoke(_ProbeState(value="ok"), config, durability="sync")
    snapshot = await graph.aget_state(config)
    await saver.adelete_thread(thread_id)
    if snapshot.values.get("value") != "ok":
        raise RuntimeError("Checkpoint read/write probe failed")
