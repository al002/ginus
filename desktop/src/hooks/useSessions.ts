import { useCallback, useEffect, useEffectEvent, useRef, useState } from 'react'
import { createDrafts } from './drafts.ts'
import { createSession, isEmptySession, type Session } from '../types.ts'
import { deleteSession, getSession, listSessions, renameSession } from '../api/sessions.ts'

export function useSessions(connected: boolean, onError: (key: string) => void) {
  const [drafts] = useState(createDrafts)
  const [sessions, setSessions] = useState<Session[]>(() => [createSession()])
  const [activeId, setActiveId] = useState<string | null>(null)
  const activeSession = sessions.find(session => session.id === activeId) ?? sessions[0]
  const report = useEffectEvent(onError)
  const detailRequest = useRef<AbortController | null>(null)
  const loaded = useRef(false)

  useEffect(() => {
    if (!connected || loaded.current) return
    const controller = new AbortController()
    listSessions(controller.signal).then(items => {
      if (controller.signal.aborted) return
      loaded.current = true
      setSessions(previous => {
        const known = new Set(previous.map(session => session.id))
        return [...previous, ...items.filter(item => !known.has(item.id))]
      })
    }).catch(() => {
      if (!controller.signal.aborted) report('sessions.listError')
    })
    return () => controller.abort()
  }, [connected])

  useEffect(() => () => detailRequest.current?.abort(), [])

  const updateSession = useCallback((patch: Partial<Session>) => {
    setSessions(previous => previous.map(session => session.id === activeSession.id ? { ...session, ...patch } : session))
  }, [activeSession.id])

  function snapshotDraft() {
    const draft = drafts.read(activeSession.id)
    if (draft !== activeSession.draft) updateSession({ draft })
  }

  function newSession() {
    detailRequest.current?.abort()
    snapshotDraft()
    const empty = sessions.find(item => isEmptySession({ ...item, draft: drafts.read(item.id) }))
    const session = empty ?? createSession()
    if (!empty) setSessions(previous => [session, ...previous])
    setActiveId(session.id)
  }

  function openSession(selection: string | Session) {
    detailRequest.current?.abort()
    snapshotDraft()
    const id = typeof selection === 'string' ? selection : selection.id
    setActiveId(id)
    const target = sessions.find(item => item.id === id)
    if (!target && typeof selection !== 'string') {
      // Scheduled runs may have started since the session list was loaded.
      setSessions(items => items.some(item => item.id === id) ? items : [selection, ...items])
      return
    }
    if (!target?.remote) return
    const controller = new AbortController()
    detailRequest.current = controller
    getSession(id, controller.signal).then(detail => {
      if (controller.signal.aborted) return
      // A completed rename replaces the metadata object while this GET is in flight.
      setSessions(items => items.map(item => item.remote === target.remote ? { ...item, ...detail } : item))
    }).catch(() => {
      if (!controller.signal.aborted) onError('sessions.detailError')
    })
  }

  async function rename(session: Session, title: string) {
    const updated = session.remote ? await renameSession(session.id, title) : { title }
    setSessions(items => items.map(item => item.id === session.id ? { ...item, ...updated } : item))
  }

  async function remove(session: Session) {
    if (session.remote) await deleteSession(session.id)
    drafts.write(session.id, '')
    const fallback = createSession()
    setSessions(items => {
      const remaining = items.filter(item => item.id !== session.id)
      return remaining.length ? remaining : [fallback]
    })
    setActiveId(current => current === session.id ? null : current)
  }

  function detachTask(taskId: string) {
    setSessions(items => items.map(item => item.remote?.taskId === taskId
      ? { ...item, remote: { ...item.remote, taskId: null } }
      : item))
  }

  return { drafts, detachTask, snapshotDraft, sessions, activeSession, updateSession, newSession, openSession, renameSession: rename, deleteSession: remove }
}
