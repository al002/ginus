export type SessionMode = 'agent' | 'ask' | 'plan'
export type Attachment = { id: string; name: string; size: number }

export type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
}

export type Session = {
  id: string
  title: string
  draft: string
  messages: Message[]
  modelKey?: string
  mode: SessionMode
  attachments: Attachment[]
}

export function createSession(): Session {
  return { id: crypto.randomUUID(), title: '', draft: '', messages: [], mode: 'agent', attachments: [] }
}

/** Nothing the user would want to find again has been put into this session yet. */
export function isEmptySession(session: Session) {
  return !session.title.trim() && !session.draft.trim() && !session.attachments.length && !session.messages.length
}

export function isSavedSession(session: Session) {
  return !isEmptySession(session)
}

export const MAX_SESSION_TITLE_LENGTH = 200

/** First line of the draft becomes the title, bounded to what the backend accepts. */
export function nextSessionTitle(currentTitle: string, draft: string) {
  const title = (currentTitle.trim() || draft.split('\n')[0]).trim()
  return title.slice(0, MAX_SESSION_TITLE_LENGTH)
}

/** Lowercased haystack used by session search. */
export function sessionSearchText(session: Session) {
  return [session.title, session.draft, ...session.messages.map((message) => message.content)]
    .join('\n')
    .toLocaleLowerCase()
}
