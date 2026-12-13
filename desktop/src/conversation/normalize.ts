import type { ServerMessage, Source } from './protocol.ts'

export type UiMessage = {
  id: string
  seq: number
  turnSeq?: number
  role: ServerMessage['role']
  text: string
  runId?: string
  status?: ServerMessage['status']
  sources: Source[]
  error?: NonNullable<ServerMessage['error']>
  createdAt: string
}

export function normalizeMessage(message: ServerMessage): UiMessage {
  const textBlock = message.content?.find((block) => block.type === 'text')
  const sourceBlock = message.content?.find((block) => block.type === 'sources')

  // Older cancelled records stored the status label as the reply.
  const legacyNotice = message.status === 'cancelled' &&
    (textBlock?.text === 'You stopped' || textBlock?.text === 'The run was cancelled.')

  return {
    id: message.message_id,
    seq: message.seq,
    turnSeq: message.turn_seq,
    role: message.role,
    text: message.role === 'user' ? message.text ?? '' : legacyNotice ? '' : textBlock?.text ?? '',
    runId: message.run_id,
    status: message.status,
    sources: sourceBlock?.sources ?? [],
    error: message.error ?? undefined,
    createdAt: message.created_at,
  }
}
