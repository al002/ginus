import { normalizeMessage, type UiMessage } from './normalize.ts'
import {
  isRunPhase,
  type MessageAppendedEvent,
  type MessageReplacedEvent,
  type MessageDeltaEvent,
  type RunPhase,
  type RunStatusEvent,
  type ServerMessage,
  type SessionSnapshotEvent,
  type RunInterrupt,
} from './protocol.ts'

type TerminalRunPhase = 'completed' | 'failed' | 'cancelled'

export type ActiveRun = {
  runId: string
  phase: Exclude<RunPhase, TerminalRunPhase>
  toolName?: string
  interrupt?: RunInterrupt
}

export type ConversationState = {
  sessionId: string
  messages: UiMessage[]
  revision: number
  activeRun: ActiveRun | null
  loading: boolean
  subscribed: boolean
  error: string | null
  streamIndexes: Record<string, number>
}

export type ConversationAction =
  | { type: 'snapshot.received'; event: SessionSnapshotEvent }
  | { type: 'message.appended'; event: MessageAppendedEvent }
  | { type: 'message.replaced'; event: MessageReplacedEvent }
  | { type: 'message.batch'; events: MessageDeltaEvent[] }
  | { type: 'message.delta'; event: MessageDeltaEvent }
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
    streamIndexes: {},
  }
}

function mergeMessages(state: ConversationState, incoming: ServerMessage[]) {
  if (!incoming.length) return state

  // Both a reconnect snapshot and a live event can finalize a stream.
  const finished = new Set(incoming.filter(m => m.role === 'assistant').map(m => m.run_id))
  if (Object.keys(state.streamIndexes).length || state.messages.some(m => m.id.startsWith('stream:'))) {
    state = {
      ...state,
      messages: state.messages.filter(m => !m.id.startsWith('stream:') || !finished.has(m.runId)),
      streamIndexes: Object.fromEntries(Object.entries(state.streamIndexes).filter(([id]) => !finished.has(id))),
    }
  }

  for (const raw of incoming) {
    if (!raw.turn_seq || !raw.run_id) continue
    state = { ...state, messages: state.messages.filter(m => m.runId !== raw.run_id || m.seq >= raw.seq) }
  }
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
  const messages = [...state.messages, ...added].sort((a, b) => (a.turnSeq ?? a.seq) - (b.turnSeq ?? b.seq))
  return { ...state, messages, revision }
}

function isTerminalPhase(phase: RunPhase): phase is TerminalRunPhase {
  return phase === 'completed' || phase === 'failed' || phase === 'cancelled'
}

function hasRunResult(messages: UiMessage[], runId: string) {
  return messages.some((message) => message.role === 'assistant' && message.runId === runId && message.id !== `stream:${runId}`)
}

function restartStopped(state: ConversationState, runId: string): ConversationState {
  const stopped = state.messages.find(m => m.runId === runId && m.status === 'cancelled')
  if (!stopped) return state
  return {
    ...state,
    streamIndexes: {},
    messages: state.messages.slice(0, state.messages.indexOf(stopped) + 1).map(m => m === stopped
      ? { ...m, id: `stream:${runId}`, text: '', status: 'partial', sources: [], error: undefined }
      : m),
  }
}

function appendBatch(state: ConversationState, events: MessageDeltaEvent[]) {
  const streams = new Map<string, MessageDeltaEvent>()
  for (const event of events) {
    if (event.session_id !== state.sessionId) continue
    const previous = streams.get(event.run_id)
    const index = previous?.index ?? state.streamIndexes[event.run_id]
    if (index !== undefined && event.index <= index) continue
    streams.set(event.run_id, previous ? { ...event, delta: previous.delta + event.delta } : event)
  }
  for (const event of streams.values()) state = appendDelta(state, event)
  return state
}

function appendDelta(state: ConversationState, event: MessageDeltaEvent): ConversationState {
  const previousIndex = state.streamIndexes[event.run_id]
  if (previousIndex !== undefined && event.index <= previousIndex) return state
  const id = `stream:${event.run_id}`
  if (previousIndex === undefined && hasRunResult(state.messages, event.run_id)) return state
  const existing = state.messages.find((message) => message.id === id)
  if (existing) {
    return {
      ...state,
      streamIndexes: { ...state.streamIndexes, [event.run_id]: event.index },
      messages: state.messages.map((message) => message.id === id
        ? { ...message, text: message.text + event.delta }
        : message),
    }
  }
  return {
    ...state,
    streamIndexes: { ...state.streamIndexes, [event.run_id]: event.index },
    messages: [...state.messages, {
      id,
      seq: Number.MAX_SAFE_INTEGER,
      role: 'assistant',
      text: event.delta,
      runId: event.run_id,
      status: 'partial',
      sources: [],
      createdAt: new Date().toISOString(),
    }],
  }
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
      // A full subscription snapshot also reflects turns discarded while offline.
      const streams = state.messages.filter(m => m.id === `stream:${active_run?.run_id}`)
      if (revision < state.revision) return { ...state, loading: false, subscribed: true }
      const merged = mergeMessages(revision >= state.revision
        ? { ...state, messages: streams, streamIndexes: streams.length ? state.streamIndexes : {} }
        : state, messages)
      let activeRun = state.activeRun
      if (revision >= state.revision) {
        activeRun = active_run && isRunPhase(active_run.status) &&
          !isTerminalPhase(active_run.status) && !hasRunResult(merged.messages.filter(m => m.status !== 'cancelled'), active_run.run_id)
          ? { runId: active_run.run_id, phase: active_run.status, interrupt: active_run.approval ?? active_run.interrupt }
          : null
      }
      return {
        ...(activeRun ? restartStopped(merged, activeRun.runId) : merged),
        revision: Math.max(merged.revision, revision),
        activeRun,
        loading: false,
        subscribed: true,
        error: null,
      }
    }
    case 'message.replaced': {
      const { message, run_id } = action.event
      if (message.seq <= state.revision) return state
      const index = state.messages.findIndex(m => m.id === message.message_id)
      if (index < 0) return state
      return conversationReducer({
        ...state,
        messages: [...state.messages.slice(0, index), normalizeMessage(message)],
        revision: message.seq,
        streamIndexes: {},
        activeRun: null,
      }, { type: 'send.accepted', runId: run_id })
    }
    case 'message.appended':
      return mergeMessages(state, [action.event.message])
    case 'message.batch':
      return appendBatch(state, action.events)
    case 'message.delta':
      return appendDelta(state, action.event)
    case 'run.status': {
      const { phase, run_id, tool_name, interrupt, approval } = action.event
      if (isTerminalPhase(phase)) {
        return state.activeRun?.runId === run_id ? { ...state, activeRun: null } : state
      }
      return {
        ...(phase === 'running' ? restartStopped(state, run_id) : state),
        activeRun: { runId: run_id, phase, toolName: tool_name ?? undefined, interrupt: approval ?? interrupt ?? undefined },
      }
    }
    case 'send.accepted': {
      if (action.sessionId !== undefined && action.sessionId !== state.sessionId) return state
      const { runId } = action
      // Events can arrive ahead of the acknowledgement.
      const activeRun = state.activeRun ?? (hasRunResult(state.messages, runId) ? null : { runId, phase: 'running' as const })
      if (hasRunResult(state.messages, runId) || state.messages.some((message) => message.id === `stream:${runId}`)) {
        return { ...state, activeRun, error: null }
      }
      return {
        ...state,
        activeRun,
        error: null,
        messages: [...state.messages, {
          id: `stream:${runId}`,
          seq: Number.MAX_SAFE_INTEGER,
          role: 'assistant',
          text: '',
          runId,
          status: 'partial',
          sources: [],
          createdAt: new Date().toISOString(),
        }],
      }
    }
    case 'session.changed':
      return state.sessionId === action.sessionId ? state : createConversationState(action.sessionId)
  }
}
