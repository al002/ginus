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
from ginus.agent.factory import RunFactory
from ginus.agent.nodes.finalize import failed_result
from ginus.agent.runtime import RunContext
from ginus.agent.state import RunState, initial_state
from ginus.persistence.app_db.workspaces import WorkspaceRepository
from ginus.persistence.conversations import ConversationStore
from ginus.persistence.records import Run, Session
from ginus.services.approval import (
    ApprovalAnswer,
    ApprovalStateChanged,
    ApprovalView,
    pending_approval,
    public_approval,
    read_checkpoint,
)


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
        resume: ApprovalAnswer | None = None,
    ) -> tuple[dict | None, bool, ApprovalView | None]:
        run_id = run["run_id"]
        config: RunnableConfig = {
            "configurable": {"thread_id": run_id},
            "recursion_limit": self.limits.recursion_limit,
        }
        snapshot = (
            await read_checkpoint(self.graph, run_id)
            if resume
            else await self.graph.aget_state(config)
        )
        if resume:
            pending_call = pending_approval(snapshot, run_id, run["session_id"])
            if (
                pending_call != resume.pending
                or pending_call["interrupt_id"] != resume.interrupt_id
            ):
                raise ApprovalStateChanged()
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
            if resume:
                raise ApprovalStateChanged()
            return failed_result("workspace_unavailable", retryable=True), False, None

        async with self.factory.run(
            session=session,
            workspace=workspace,
            run=run,
            cancel=cancel,
            emitter=emitter,
        ) as context:
            if pending and values.get("fingerprint") == context.fingerprint:
                emitter.writes.restore(values)
                active_ms = values.get("usage", {}).get("active_ms", 0)
                context = replace(context, deadline=context.deadline - active_ms / 1000)
                state = (
                    Command(resume={resume.interrupt_id: resume.decision})
                    if resume is not None
                    else None
                )
            else:
                if resume is not None:
                    raise ApprovalStateChanged()
                checkpoint = snapshot.config["configurable"].get("checkpoint_id")
                if values or pending or checkpoint:
                    await self.saver.adelete_thread(run_id)
                state = await asyncio.to_thread(
                    self._initial_state, session, run, context
                )
            final = await self.graph.ainvoke(
                state, config, context=context, durability="sync"
            )
            if interrupts := final.get("__interrupt__"):
                latest = await read_checkpoint(self.graph, run_id)
                interruption = public_approval(latest)
                if (
                    interruption is None
                    or not isinstance(interrupts, (tuple, list))
                    or len(interrupts) != 1
                    or getattr(interrupts[0], "id", None)
                    != interruption["interrupt_id"]
                    or getattr(interrupts[0], "value", None)
                    != latest.values["pending_approval"]
                    or latest.values.get("run_id") != run_id
                    or latest.values.get("session_id") != run["session_id"]
                ):
                    raise ApprovalStateChanged()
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
