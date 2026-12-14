import { useCallback, useEffect, useReducer } from 'react'
import { cancelRun, decideRun, dismissRun, editMessage, resumeRun, sendMessage, subscribeSession } from '../api/conversation.ts'
import { backendSocket } from '../api/websocket.ts'
import { isConversationEvent, type MessageDeltaEvent } from './protocol.ts'
import { conversationReducer, createConversationState } from './reducer.ts'

export function useConversation(sessionId: string, connected: boolean, enabled = true) {
  const [state, dispatch] = useReducer(conversationReducer, sessionId, createConversationState)
  const current = state.sessionId === sessionId ? state : createConversationState(sessionId)
  const shouldSubscribe = connected && enabled

  useEffect(() => {
    dispatch({ type: 'session.changed', sessionId })
    if (!shouldSubscribe) {
      dispatch({ type: 'subscribe.stopped' })
      return
    }

    let disposed = false
    dispatch({ type: 'subscribe.started' })

    // Limit Markdown parsing during bursts without delaying run controls.
    const pending: MessageDeltaEvent[] = []
    let timer: ReturnType<typeof setTimeout> | undefined
    function flush() {
      clearTimeout(timer)
      for (const event of pending) dispatch({ type: 'message.delta', event })
      pending.length = 0
    }

    const unsubscribe = backendSocket.onEvent((raw) => {
      // The subscription ack carries the snapshot for this request.
      if (disposed || raw.type === 'session.snapshot' || !isConversationEvent(raw, sessionId)) return
      if (raw.type === 'message.delta') {
        if (!pending.length) timer = setTimeout(flush, 40)
        pending.push(raw)
        return
      }
      if (raw.type === 'message.replaced') {
        flush()
        dispatch({ type: 'message.replaced', event: raw })
      }
      if (raw.type === 'message.appended') {
        flush()
        dispatch({ type: 'message.appended', event: raw })
      }
      if (raw.type === 'run.status') dispatch({ type: 'run.status', event: raw })
    })

    subscribeSession(sessionId, 0).then((event) => {
      if (!disposed) dispatch({ type: 'snapshot.received', event })
    }).catch((error: unknown) => {
      if (disposed || backendSocket.state !== 'connected') return
      dispatch({
        type: 'subscribe.failed',
        message: error instanceof Error ? error.message : 'conversation.requestFailed',
      })
    })

    return () => {
      disposed = true
      clearTimeout(timer)
      unsubscribe()
    }
  }, [sessionId, shouldSubscribe])

  const submit = useCallback(async (text: string) => {
    const result = await sendMessage(sessionId, text)
    dispatch({ type: 'send.accepted', sessionId, runId: result.run_id })
    return result
  }, [sessionId])

  const { activeRun } = current
  const cancel = useCallback(() => {
    if (!activeRun) return Promise.reject(new Error('No active run'))
    return cancelRun(sessionId, activeRun.runId)
  }, [sessionId, activeRun])

  const resume = useCallback(() => {
    if (activeRun?.phase !== 'interrupted') return Promise.reject(new Error('No interrupted run'))
    return resumeRun(sessionId, activeRun.runId)
  }, [sessionId, activeRun])

  const dismiss = useCallback(() => {
    if (activeRun?.phase !== 'interrupted') return Promise.reject(new Error('No interrupted run'))
    return dismissRun(sessionId, activeRun.runId)
  }, [sessionId, activeRun])

  const decide = useCallback((decision: 'approve' | 'reject') => {
    if (activeRun?.phase !== 'interrupted' || !activeRun.interrupt?.interrupt_id) return Promise.reject(new Error('No approval interrupt'))
    return decideRun(sessionId, activeRun.runId, activeRun.interrupt.interrupt_id, decision)
  }, [sessionId, activeRun])

  return {
    ...current,
    loading: shouldSubscribe && current.loading,
    subscribed: shouldSubscribe && current.subscribed,
    submit,
    edit: (id: string, text: string) => editMessage(sessionId, id, text, current.revision),
    cancel,
    resume,
    resumeStopped: (runId: string) => resumeRun(sessionId, runId),
    dismiss,
    approve: () => decide('approve'),
    reject: () => decide('reject'),
  }
}
