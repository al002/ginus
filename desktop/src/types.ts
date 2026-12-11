export type SessionMode = 'agent' | 'ask' | 'plan'
export type Attachment = { id: string; name: string; size: number }
export type Session = {
  id: string
  title: string
  draft: string
  messages: string[]
  modelKey?: string
  mode: SessionMode
  attachments: Attachment[]
}

export function createSession(): Session {
  return { id: crypto.randomUUID(), title: '', draft: '', messages: [], mode: 'agent', attachments: [] }
}
