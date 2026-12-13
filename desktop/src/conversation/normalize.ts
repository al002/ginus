import type { ServerMessage, Source } from './protocol.ts'

export type UiMessage = {
  id: string
  seq: number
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

  return {
    id: message.message_id,
    seq: message.seq,
    role: message.role,
    text: message.role === 'user' ? message.text ?? '' : textBlock?.text ?? '',
    runId: message.run_id,
    status: message.status,
    sources: sourceBlock?.sources ?? [],
    error: message.error ?? undefined,
    createdAt: message.created_at,
  }
}
