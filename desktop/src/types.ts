import type { SessionMode } from './conversation/protocol.ts'

export type { SessionMode } from './conversation/protocol.ts'
export type Attachment = { id: string; name: string; size: number }

export type ExecutionState = 'idle' | 'creating'

export type Session = {
  remote?: { providerId: string; model: string; updatedAt: string; taskId: string | null; taskRunSource?: 'manual' | 'schedule' | null }
  id: string
  title: string
  draft: string
  modelKey?: string
  mode: SessionMode
  attachments: Attachment[]
  createdAt: number
  executionState: ExecutionState
}

export function createSession(): Session {
  return { id: crypto.randomUUID(), title: '', draft: '', mode: 'agent', attachments: [], createdAt: Date.now(), executionState: 'idle' }
}

/** Nothing the user would want to find again has been put into this session yet. */
export function isEmptySession(session: Session) {
  return !session.remote && session.executionState === 'idle' &&
    !session.title.trim() && !session.draft.trim() && !session.attachments.length
}

export function listedSessions(sessions: Session[]) {
  return sessions.filter(session => !isEmptySession(session))
    .map(session => ({ session, time: Date.parse(session.remote?.updatedAt ?? '') || session.createdAt }))
    .sort((a, b) => b.time - a.time)
    .map(item => item.session)
}

export function recentSessions(listed: Session[]) {
  return listed.filter(session => !session.remote?.taskId).slice(0, 20)
}

export const MAX_SESSION_TITLE_LENGTH = 200

/** First line of the draft becomes the title, bounded to what the backend accepts. */
export function nextSessionTitle(currentTitle: string, draft: string) {
  const title = (currentTitle.trim() || draft.split('\n')[0]).trim()
  return Array.from(title).slice(0, MAX_SESSION_TITLE_LENGTH).join('')
}

/** Lowercased haystack used by session search. */
export function sessionSearchText(session: Session) {
  return `${session.title}\n${session.draft}`.toLocaleLowerCase()
}

const scheduleFormats = new Map<string, Intl.DateTimeFormat>()

function scheduleFormat(language: string, kind: 'time' | 'weekday' | 'date') {
  const key = language + kind
  let format = scheduleFormats.get(key)
  if (!format) {
    format = new Intl.DateTimeFormat(language, kind === 'time'
      ? { hour: '2-digit', minute: '2-digit', hour12: false }
      : kind === 'weekday' ? { weekday: 'short' } : { month: 'numeric', day: 'numeric' })
    scheduleFormats.set(key, format)
  }
  return format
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
  if (days === 1) return yesterday
  return scheduleFormat(language, days <= 0 ? 'time' : days < 7 ? 'weekday' : 'date').format(date)
}
