import { useCallback, useState } from 'react'
import { createSession, isEmptySession, type Session } from '../types.ts'

/**
 * Owns the session list and the active selection. Kept out of the layout
 * component so view state (sidebar, settings, shortcuts) cannot accidentally
 * become the source of truth for session data.
 */
export function useSessions() {
  const [sessions, setSessions] = useState<Session[]>(() => [createSession()])
  const [activeId, setActiveId] = useState<string | null>(null)
  const activeSession = sessions.find((session) => session.id === activeId) ?? sessions[0]

  const updateSession = useCallback((patch: Partial<Session>) => {
    setSessions((previous) => previous.map((session) => session.id === activeSession.id ? { ...session, ...patch } : session))
  }, [activeSession.id])

  /** Reuse an untouched draft instead of piling up empty sessions. Returns its id. */
  const newSession = useCallback(() => {
    const empty = sessions.find(isEmptySession)
    if (empty) {
      setActiveId(empty.id)
      return empty.id
    }
    const session = createSession()
    setSessions((previous) => [session, ...previous])
    setActiveId(session.id)
    return session.id
  }, [sessions])

  const openSession = useCallback((id: string) => setActiveId(id), [])

  return { sessions, activeSession, updateSession, newSession, openSession }
}
