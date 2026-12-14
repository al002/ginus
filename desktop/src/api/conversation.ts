import { backendSocket } from './websocket.ts'
import { isConversationEvent } from '../conversation/protocol.ts'

export async function subscribeSession(sessionId: string, afterSeq: number) {
  const snapshot = await backendSocket.request('session.subscribe', {
    session_id: sessionId,
    after_seq: afterSeq,
  })
  if (!isConversationEvent(snapshot, sessionId) || snapshot.type !== 'session.snapshot') {
    throw new Error('Invalid session snapshot')
  }
  return snapshot
}

export function sendMessage(sessionId: string, text: string) {
  return backendSocket.request<{
    run_id: string
    user_message_id: string
    status: 'running'
  }>('message.send', { session_id: sessionId, text })
}

export function editMessage(sessionId: string, messageId: string, text: string, revision: number) {
  return backendSocket.request('message.edit', { session_id: sessionId, message_id: messageId, text, revision })
}

export function cancelRun(sessionId: string, runId: string) {
  return backendSocket.request<{ status: string }>('run.cancel', {
    session_id: sessionId,
    run_id: runId,
  })
}

export function resumeRun(sessionId: string, runId: string) {
  return backendSocket.request<{ run_id: string; status: string }>('run.resume', {
    session_id: sessionId,
    run_id: runId,
  })
}

export function dismissRun(sessionId: string, runId: string) {
  return backendSocket.request<{ status: string }>('run.dismiss', {
    session_id: sessionId,
    run_id: runId,
  })
}

export function decideRun(sessionId: string, runId: string, interruptId: string, decision: 'approve' | 'reject') {
  return backendSocket.request<{ run_id: string; status: string }>('run.decide', {
    session_id: sessionId,
    run_id: runId,
    interrupt_id: interruptId,
    decision,
  })
}
