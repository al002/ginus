import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { backendSocket, WebSocketCommandError } from '../api/websocket'
import { persistSession } from '../api/sessions'
import { useConversation } from '../conversation/useConversation'
import { availableModels } from '../providers/catalog'
import type { Provider } from '../providers/types'
import type { RunAction } from '../components/RunStatus'
import { nextSessionTitle, type Session } from '../types'
import type { useSessions } from './useSessions'

type PendingFirstSend = { sessionId: string; text: string }

export function useSessionCommands(
  { activeSession, drafts, updateSession, renameSession, deleteSession }: ReturnType<typeof useSessions>,
  connected: boolean,
  providers: Provider[],
  defaultModel: string | null,
  setToast: (message: string) => void,
) {
  const { t } = useTranslation()
  const inFlight = useRef(new Set<string>())
  const [busySessionIds, setBusySessionIds] = useState<ReadonlySet<string>>(() => new Set())
  const firstSend = useRef<PendingFirstSend | null>(null)
  const modelChoices = availableModels(providers)
  const remote = activeSession.remote
  const conversation = useConversation(activeSession.id, connected, Boolean(remote))
  const runActive = Boolean(conversation.activeRun)
  const sessionBusy = busySessionIds.has(activeSession.id)
  const savedChoice = remote && modelChoices.find(choice => choice.model.name === remote.model &&
    providers.some(provider => provider.id === choice.providerId && provider.providerId === remote.providerId))
  const effectiveDefault = remote ? savedChoice?.key ?? null : defaultModel

  function beginSessionOperation(sessionId: string) {
    if (inFlight.current.has(sessionId)) return false
    inFlight.current.add(sessionId)
    setBusySessionIds(new Set(inFlight.current))
    return true
  }

  function finishSessionOperation(sessionId: string) {
    inFlight.current.delete(sessionId)
    setBusySessionIds(new Set(inFlight.current))
  }

  async function sendDraft(text: string) {
    const sessionId = activeSession.id
    try {
      await conversation.submit(text)
      drafts.write(sessionId, '')
      updateSession({
        draft: '',
        remote: activeSession.remote
          ? { ...activeSession.remote, updatedAt: new Date().toISOString() }
          : activeSession.remote,
      })
    } catch (error) {
      if (error instanceof WebSocketCommandError && (error.code === 'run_busy' || error.code === 'run_open')) {
        setToast(t('conversation.runBusy'))
      } else {
        setToast(t(backendSocket.state === 'connected' ? 'conversation.sendError' : 'conversation.waitingForService'))
      }
    } finally {
      finishSessionOperation(sessionId)
    }
  }

  async function editAndSend(id: string, text: string) {
    if (!conversation.subscribed || runActive || !beginSessionOperation(activeSession.id)) return
    try {
      await conversation.edit(id, text)
    } catch {
      setToast(t('conversation.editError'))
    } finally {
      finishSessionOperation(activeSession.id)
    }
  }

  async function resumeStopped(runId: string) {
    if (!conversation.subscribed || runActive || !beginSessionOperation(activeSession.id)) return
    try {
      await conversation.resumeStopped(runId)
    } catch {
      setToast(t('conversation.run.actionError'))
    } finally {
      finishSessionOperation(activeSession.id)
    }
  }

  const sendFirstWhenSubscribed = useEffectEvent(() => {
    const pending = firstSend.current
    if (!pending) return

    const isCurrent = pending.sessionId === activeSession.id
    if (isCurrent && connected && !conversation.error && !conversation.subscribed) return

    firstSend.current = null
    if (isCurrent && connected && conversation.subscribed && !runActive) {
      void sendDraft(pending.text)
      return
    }

    finishSessionOperation(pending.sessionId)
    if (!isCurrent) return
    if (!connected) setToast(t('conversation.waitingForService'))
    else if (runActive) setToast(t('conversation.runBusy'))
    else setToast(t('conversation.subscribeError'))
  })

  useEffect(() => {
    sendFirstWhenSubscribed()
  }, [activeSession.id, connected, conversation.error, conversation.subscribed, runActive])

  async function submitSession() {
    const { id: sessionId, mode, attachments, executionState } = activeSession
    const text = drafts.read(sessionId).trim()
    if (!text || executionState === 'creating' || runActive || inFlight.current.has(sessionId)) return
    if (attachments.length) {
      setToast(t('context.pendingHint'))
      return
    }
    if (!['agent', 'ask', 'plan'].includes(mode)) {
      setToast(t('conversation.agentRequired'))
      return
    }
    const choice = remote ? savedChoice : modelChoices.find(item => item.key === (activeSession.modelKey ?? effectiveDefault))
    const providerId = choice && providers.find(item => item.id === choice.providerId)?.providerId
    if (!choice?.model.name || !providerId) {
      setToast(t('conversation.modelRequired'))
      return
    }
    if (!connected) {
      setToast(t('conversation.waitingForService'))
      return
    }
    if (remote && !conversation.subscribed) {
      setToast(t(conversation.error ? 'conversation.subscribeError' : 'conversation.waitingForHistory'))
      return
    }

    if (!beginSessionOperation(sessionId)) return
    if (remote) {
      await sendDraft(text)
      return
    }

    const pending = { sessionId, text }
    firstSend.current = pending
    updateSession({ executionState: 'creating' })
    try {
      const saved = await persistSession({
        session_id: sessionId,
        agent_type: mode,
        provider_id: providerId,
        model: choice.model.name,
        title: nextSessionTitle(activeSession.title, text),
      })
      updateSession({ ...saved, executionState: 'idle' })
    } catch {
      updateSession({ executionState: 'idle' })
      if (firstSend.current !== pending) return
      firstSend.current = null
      finishSessionOperation(sessionId)
      setToast(t('conversation.createError'))
    }
  }

  async function performRunAction(action: RunAction) {
    const { id } = activeSession
    const run = conversation.activeRun
    if (!conversation.subscribed || !run || run.phase === 'cancelling' || !beginSessionOperation(id)) return

    try {
      await conversation[action]()
      if (action === 'reject') setToast(t('conversation.run.rejected'))
    } catch {
      setToast(t(backendSocket.state === 'connected' ? 'conversation.run.actionError' : 'conversation.waitingForService'))
    } finally {
      finishSessionOperation(id)
    }
  }

  async function renameSessionWithToast(session: Session, title: string) {
    if (session.executionState === 'creating' || inFlight.current.has(session.id)) return
    try { await renameSession(session, title) } catch { setToast(t('sessions.saveError')) }
  }

  async function deleteSessionWithToast(session: Session) {
    if (session.executionState === 'creating' || !beginSessionOperation(session.id)) return
    try {
      // The service blocks new runs and waits for the current run to stop before deleting.
      await deleteSession(session)
    } catch {
      setToast(t('sessions.deleteError'))
    } finally {
      finishSessionOperation(session.id)
    }
  }

  const canEdit = !runActive && !sessionBusy && conversation.subscribed
  return {
    activeRun: conversation.activeRun,
    messages: conversation.messages,
    runActionsDisabled: sessionBusy || !conversation.subscribed,
    busy: sessionBusy,
    modelChoices,
    defaultModel: effectiveDefault,
    onRunAction: performRunAction,
    onSubmit: submitSession,
    onEdit: canEdit ? editAndSend : undefined,
    onResumeStopped: canEdit ? resumeStopped : undefined,
    onRenameSession: renameSessionWithToast,
    onDeleteSession: deleteSessionWithToast,
  }
}
