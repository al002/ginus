import { useCallback, useEffect, useEffectEvent, useReducer } from 'react'
import { cancelRun, dismissRun, resumeRun, sendMessage, subscribeSession } from '../api/conversation.ts'
import { backendSocket } from '../api/websocket.ts'
import { isConversationEvent } from './protocol.ts'
import { conversationReducer, createConversationState } from './reducer.ts'

export function useConversation(sessionId: string, connected: boolean, enabled = true) {
  const [state, dispatch] = useReducer(conversationReducer, sessionId, createConversationState)
  const current = state.sessionId === sessionId ? state : createConversationState(sessionId)
  const shouldSubscribe = connected && enabled
  const readRevision = useEffectEvent((id: string) => state.sessionId === id ? state.revision : 0)

  useEffect(() => {
    dispatch({ type: 'session.changed', sessionId })
    if (!shouldSubscribe) {
      dispatch({ type: 'subscribe.stopped' })
      return
    }

    const afterSeq = readRevision(sessionId)
    let disposed = false
    dispatch({ type: 'subscribe.started' })

    const unsubscribe = backendSocket.onEvent((raw) => {
      // The subscription ack carries the snapshot for this request.
      if (disposed || raw.type === 'session.snapshot' || !isConversationEvent(raw, sessionId)) return
      if (raw.type === 'message.appended') dispatch({ type: 'message.appended', event: raw })
      if (raw.type === 'run.status') dispatch({ type: 'run.status', event: raw })
    })

    subscribeSession(sessionId, afterSeq).then((event) => {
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

  return {
    ...current,
    loading: shouldSubscribe && current.loading,
    subscribed: shouldSubscribe && current.subscribed,
    submit,
    cancel,
    resume,
    dismiss,
  }
}
