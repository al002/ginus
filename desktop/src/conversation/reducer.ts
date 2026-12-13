import { normalizeMessage, type UiMessage } from './normalize.ts'
import {
  isRunPhase,
  type MessageAppendedEvent,
  type RunPhase,
  type RunStatusEvent,
  type ServerMessage,
  type SessionSnapshotEvent,
} from './protocol.ts'

type TerminalRunPhase = 'completed' | 'failed' | 'cancelled'

export type ActiveRun = {
  runId: string
  phase: Exclude<RunPhase, TerminalRunPhase>
  toolName?: string
}

export type ConversationState = {
  sessionId: string
  messages: UiMessage[]
  revision: number
  activeRun: ActiveRun | null
  loading: boolean
  subscribed: boolean
  error: string | null
}

export type ConversationAction =
  | { type: 'snapshot.received'; event: SessionSnapshotEvent }
  | { type: 'message.appended'; event: MessageAppendedEvent }
  | { type: 'run.status'; event: RunStatusEvent }
  | { type: 'subscribe.started' }
  | { type: 'subscribe.stopped' }
  | { type: 'subscribe.failed'; message: string }
  | { type: 'send.accepted'; runId: string; sessionId?: string }
  | { type: 'session.changed'; sessionId: string }

export function createConversationState(sessionId: string): ConversationState {
  return {
    sessionId,
    messages: [],
    revision: 0,
    activeRun: null,
    loading: false,
    subscribed: false,
    error: null,
  }
}

function mergeMessages(state: ConversationState, incoming: ServerMessage[]) {
  if (!incoming.length) return state

  const ids = new Set(state.messages.map((message) => message.id))
  const sequences = new Set(state.messages.map((message) => message.seq))
  const added: UiMessage[] = []
  let revision = state.revision

  for (const raw of incoming) {
    const { message_id, seq } = raw
    if (!Number.isSafeInteger(seq) || seq <= 0 || ids.has(message_id) || sequences.has(seq)) continue

    ids.add(message_id)
    sequences.add(seq)
    added.push(normalizeMessage(raw))
    revision = Math.max(revision, seq)
  }

  if (!added.length) return state
  const messages = [...state.messages, ...added].sort((a, b) => a.seq - b.seq)
  return { ...state, messages, revision }
}

function isTerminalPhase(phase: RunPhase): phase is TerminalRunPhase {
  return phase === 'completed' || phase === 'failed' || phase === 'cancelled'
}

function hasRunResult(messages: UiMessage[], runId: string) {
  return messages.some((message) => message.role === 'assistant' && message.runId === runId)
}

export function conversationReducer(
  state: ConversationState,
  action: ConversationAction,
): ConversationState {
  if ('event' in action && action.event.session_id !== state.sessionId) return state

  switch (action.type) {
    case 'subscribe.started':
      return { ...state, loading: true, subscribed: false, error: null }
    case 'subscribe.stopped':
      return state.loading || state.subscribed ? { ...state, loading: false, subscribed: false } : state
    case 'subscribe.failed':
      return { ...state, loading: false, subscribed: false, error: action.message }
    case 'snapshot.received': {
      const { messages, revision, active_run } = action.event
      const merged = mergeMessages(state, messages)
      let activeRun = state.activeRun
      if (revision >= state.revision) {
        activeRun = active_run && isRunPhase(active_run.status) &&
          !isTerminalPhase(active_run.status) && !hasRunResult(merged.messages, active_run.run_id)
          ? { runId: active_run.run_id, phase: active_run.status }
          : null
      }
      return {
        ...merged,
        revision: Math.max(merged.revision, revision),
        activeRun,
        loading: false,
        subscribed: true,
        error: null,
      }
    }
    case 'message.appended':
      return mergeMessages(state, [action.event.message])
    case 'run.status': {
      const { phase, run_id, tool_name } = action.event
      if (isTerminalPhase(phase)) {
        return state.activeRun?.runId === run_id ? { ...state, activeRun: null } : state
      }
      return {
        ...state,
        activeRun: { runId: run_id, phase, toolName: tool_name ?? undefined },
      }
    }
    case 'send.accepted': {
      if (action.sessionId !== undefined && action.sessionId !== state.sessionId) return state
      const { runId } = action
      // Events can arrive ahead of the acknowledgement.
      const activeRun = state.activeRun ?? (hasRunResult(state.messages, runId) ? null : { runId, phase: 'running' as const })
      return { ...state, activeRun, error: null }
    }
    case 'session.changed':
      return state.sessionId === action.sessionId ? state : createConversationState(action.sessionId)
  }
}
