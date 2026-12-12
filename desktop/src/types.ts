export type SessionMode = 'agent' | 'ask' | 'plan'
export type Attachment = { id: string; name: string; size: number }

export type ExecutionState = 'idle' | 'creating'

export type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
}

export type Session = {
  remote?: { providerId: string; model: string; updatedAt: string }
  id: string
  title: string
  draft: string
  messages: Message[]
  modelKey?: string
  mode: SessionMode
  attachments: Attachment[]
  createdAt: number
  executionState: ExecutionState
}

export function createSession(): Session {
  return { id: crypto.randomUUID(), title: '', draft: '', messages: [], mode: 'agent', attachments: [], createdAt: Date.now(), executionState: 'idle' }
}

/** Nothing the user would want to find again has been put into this session yet. */
export function isEmptySession(session: Session) {
  return !session.title.trim() && !session.draft.trim() && !session.attachments.length && !session.messages.length
}

export function isSavedSession(session: Session) {
  return Boolean(session.remote)
}

export const MAX_SESSION_TITLE_LENGTH = 200

/** First line of the draft becomes the title, bounded to what the backend accepts. */
export function nextSessionTitle(currentTitle: string, draft: string) {
  const title = (currentTitle.trim() || draft.split('\n')[0]).trim()
  return Array.from(title).slice(0, MAX_SESSION_TITLE_LENGTH).join('')
}

/** Lowercased haystack used by session search. */
export function sessionSearchText(session: Session) {
  return [session.title, session.draft, ...session.messages.map((message) => message.content)]
    .join('\n')
    .toLocaleLowerCase()
}

/**
 * Schedule timestamps for the session rail and list: today shows the clock,
 * then "yesterday", the weekday within the week, and a date beyond it.
 */
export function formatScheduleTime(createdAt: number, language: string, yesterday: string) {
  const date = new Date(createdAt)
  const now = new Date()
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const startOfDate = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
  const days = Math.round((startOfToday - startOfDate) / 86_400_000)
  if (days <= 0) return new Intl.DateTimeFormat(language, { hour: '2-digit', minute: '2-digit', hour12: false }).format(date)
  if (days === 1) return yesterday
  if (days < 7) return new Intl.DateTimeFormat(language, { weekday: 'short' }).format(date)
  return new Intl.DateTimeFormat(language, { month: 'numeric', day: 'numeric' }).format(date)
}
