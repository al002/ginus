"""Run or resume a single checkpointed graph."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from pathlib import Path

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from ginus.agent.budget import Limits
from ginus.agent.context import render_history
from ginus.agent.events import (
    RunEmitter,
)
from ginus.agent.factory import RunAssemblyError, RunFactory
from ginus.agent.nodes.finalize import failed_result
from ginus.agent.runtime import RunContext
from ginus.agent.state import RunState, initial_state
from ginus.persistence.app_db.workspaces import WorkspaceRepository
from ginus.persistence.conversations import ConversationStore
from ginus.persistence.records import Run, Session
from ginus.services.approval import interrupt_payload


@dataclass
class GraphExecutor:
    graph: CompiledStateGraph
    saver: BaseCheckpointSaver
    factory: RunFactory
    workspaces: WorkspaceRepository
    conversations: ConversationStore
    limits: Limits

    async def execute(
        self,
        session: Session,
        run: Run,
        emitter: RunEmitter,
        *,
        cancel: asyncio.Event,
        resume: str | None = None,
    ) -> tuple[dict | None, bool, dict | None]:
        run_id = run["run_id"]
        config: RunnableConfig = {
            "configurable": {"thread_id": run_id},
            "recursion_limit": self.limits.recursion_limit,
        }
        snapshot = await self.graph.aget_state(config)
        values = snapshot.values
        pending = snapshot.next
        if values.get("result") is not None and not pending:
            return values["result"], True, None

        workspace = await asyncio.to_thread(
            self.workspaces.get, session["workspace_id"]
        )
        if workspace is None or not await asyncio.to_thread(
            Path(workspace["root_path"]).is_dir
        ):
            return failed_result("workspace_unavailable", retryable=True), False, None

        async with self.factory.run(
            session=session,
            workspace=workspace,
            run=run,
            cancel=cancel,
            emitter=emitter,
        ) as context:
            if pending and values.get("fingerprint") == context.fingerprint:
                active_ms = values.get("usage", {}).get("active_ms", 0)
                context = replace(context, deadline=context.deadline - active_ms / 1000)
                state = Command(resume=resume) if resume is not None else None
            else:
                if resume is not None:
                    raise RunAssemblyError("run_state_changed", retryable=True)
                checkpoint = snapshot.config["configurable"].get("checkpoint_id")
                if values or pending or checkpoint:
                    await self.saver.adelete_thread(run_id)
                state = await asyncio.to_thread(
                    self._initial_state, session, run, context
                )
            final = await self.graph.ainvoke(
                state, config, context=context, durability="sync"
            )
            interruption = interrupt_payload(final)
            if interruption is not None:
                return None, True, interruption
            return final["result"], True, None

    def _initial_state(
        self, session: Session, run: Run, context: RunContext
    ) -> RunState:
        records = self.conversations.records(run["session_id"])
        history, text = render_history(records, run["user_message_id"])
        return initial_state(
            session_id=run["session_id"],
            run_id=run["run_id"],
            agent_type=session["agent_type"],
            fingerprint=context.fingerprint,
            system_prompt=context.system_prompt,
            history=history,
            text=text,
        )
