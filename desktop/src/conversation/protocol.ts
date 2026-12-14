export type SessionMode = 'agent' | 'ask' | 'plan'

export type RunPhase =
  | 'queued'
  | 'running'
  | 'modeling'
  | 'tool'
  | 'finalizing'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'cancelling'
  | 'interrupted'

export type Source = {
  kind: 'file' | 'web'
  path?: string
  root_id?: string
  sha256?: string
  url?: string
  title?: string | null
  fetched_at?: string
}

export type ContentBlock =
  | { type: 'text'; text: string }
  | { type: 'sources'; sources: Source[] }

export type ServerMessage = {
  v: 1
  message_id: string
  seq: number
  turn_seq?: number
  role: 'user' | 'assistant'
  agent_type?: SessionMode
  text?: string
  run_id?: string
  status?: 'complete' | 'partial' | 'failed' | 'cancelled'
  content?: ContentBlock[]
  error?: { code: string; message?: string; retryable?: boolean } | null
  created_at: string
}

export type SessionSnapshotEvent = {
  type: 'session.snapshot'
  session_id: string
  revision: number
  messages: ServerMessage[]
  active_run: { run_id: string; status: string; approval?: RunInterrupt; interrupt?: RunInterrupt } | null
}

export type RunInterrupt = {
  interrupt_id: string
  value?: { type?: string; tool_name?: string; target?: Record<string, unknown> } | unknown
}

export type MessageAppendedEvent = {
  type: 'message.appended'
  session_id: string
  message: ServerMessage
}

export type MessageReplacedEvent = {
  type: 'message.replaced'
  session_id: string
  message: ServerMessage
  run_id: string
}

export type MessageDeltaEvent = {
  type: 'message.delta'
  session_id: string
  run_id: string
  delta: string
  index: number
}

export type RunStatusEvent = {
  type: 'run.status'
  session_id: string
  run_id: string
  phase: RunPhase
  tool_name?: string | null
  usage?: { model_calls: number; tool_calls: number; active_ms: number } | null
  interrupt?: RunInterrupt | null
  approval?: RunInterrupt | null
}

export type ConversationEvent =
  | SessionSnapshotEvent
  | MessageAppendedEvent
  | MessageReplacedEvent
  | MessageDeltaEvent
  | RunStatusEvent

const runPhases = new Set<unknown>([
  'queued',
  'running',
  'modeling',
  'tool',
  'finalizing',
  'completed',
  'failed',
  'cancelled',
  'cancelling',
  'interrupted',
])

export function isRunPhase(value: unknown): value is RunPhase {
  return runPhases.has(value)
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isOptionalString(value: unknown) {
  return value === undefined || typeof value === 'string'
}

function isSource(value: unknown): value is Source {
  if (!isRecord(value) || (value.kind !== 'file' && value.kind !== 'web')) return false
  return (
    isOptionalString(value.path) &&
    isOptionalString(value.root_id) &&
    isOptionalString(value.sha256) &&
    isOptionalString(value.url) &&
    (value.title === null || isOptionalString(value.title)) &&
    isOptionalString(value.fetched_at)
  )
}

function isContentBlock(value: unknown): value is ContentBlock {
  if (!isRecord(value) || typeof value.type !== 'string') return false
  if (value.type === 'text') return typeof value.text === 'string'
  if (value.type === 'sources') {
    return Array.isArray(value.sources) && value.sources.every(isSource)
  }
  return false
}

function isServerMessage(value: unknown): value is ServerMessage {
  if (!isRecord(value)) return false
  const seq = value.seq
  if (value.turn_seq !== undefined && (typeof value.turn_seq !== 'number' ||
    !Number.isSafeInteger(value.turn_seq) || value.turn_seq <= 0)) return false
  if (
    value.v !== 1 ||
    typeof value.message_id !== 'string' ||
    typeof seq !== 'number' ||
    !Number.isSafeInteger(seq) ||
    seq <= 0 ||
    (value.role !== 'user' && value.role !== 'assistant') ||
    typeof value.created_at !== 'string'
  ) return false

  if (value.agent_type !== undefined && value.agent_type !== 'agent' && value.agent_type !== 'ask' && value.agent_type !== 'plan') return false
  if (!isOptionalString(value.text) || !isOptionalString(value.run_id)) return false
  if (value.status !== undefined && value.status !== 'complete' && value.status !== 'partial' && value.status !== 'failed' && value.status !== 'cancelled') return false
  if (value.content !== undefined && (!Array.isArray(value.content) || !value.content.every(isContentBlock))) return false
  if (value.error !== undefined && value.error !== null) {
    if (!isRecord(value.error) || typeof value.error.code !== 'string') return false
    if (value.error.message !== undefined && typeof value.error.message !== 'string') return false
    if (value.error.retryable !== undefined && typeof value.error.retryable !== 'boolean') return false
  }
  return true
}

function hasValidPayload(value: Record<string, unknown>) {
  if (value.type === 'session.snapshot') {
    const revision = value.revision
    return (
      typeof revision === 'number' &&
      Number.isSafeInteger(revision) &&
      revision >= 0 &&
      Array.isArray(value.messages) &&
      value.messages.every(isServerMessage) &&
      (value.active_run === null || (
        isRecord(value.active_run) &&
        typeof value.active_run.run_id === 'string' &&
        typeof value.active_run.status === 'string'
      ))
    )
  }

  if (value.type === 'message.replaced') {
    return typeof value.run_id === 'string' && isServerMessage(value.message) && value.message.role === 'user'
  }
  if (value.type === 'message.appended') return isServerMessage(value.message)
  if (value.type === 'message.delta') {
    return typeof value.run_id === 'string' && typeof value.delta === 'string' &&
      typeof value.index === 'number' && Number.isSafeInteger(value.index) && value.index >= 0
  }

  if (typeof value.run_id !== 'string' || !isRunPhase(value.phase)) return false
  if (value.tool_name !== null && !isOptionalString(value.tool_name)) return false
  if (value.usage !== undefined && value.usage !== null) {
    if (!isRecord(value.usage)) return false
    if (!Number.isFinite(value.usage.model_calls) || !Number.isFinite(value.usage.tool_calls) || !Number.isFinite(value.usage.active_ms)) return false
  }
  if (value.interrupt !== undefined && value.interrupt !== null) {
    if (!isRecord(value.interrupt) || typeof value.interrupt.interrupt_id !== 'string') return false
  }
  if (value.approval !== undefined && value.approval !== null) {
    if (!isRecord(value.approval) || typeof value.approval.interrupt_id !== 'string') return false
  }
  return true
}

export function isConversationEvent(value: unknown, sessionId?: string): value is ConversationEvent {
  if (!isRecord(value)) return false
  const { type, session_id } = value
  if (type !== 'session.snapshot' && type !== 'message.appended' && type !== 'message.replaced' && type !== 'message.delta' && type !== 'run.status') return false

  if (typeof session_id !== 'string' || !hasValidPayload(value)) {
    console.debug('[conversation] Invalid event', type)
    return false
  }
  if (sessionId !== undefined && session_id !== sessionId) {
    console.debug('[conversation] Event for another session', type)
    return false
  }
  return true
}
