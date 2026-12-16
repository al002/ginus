import { httpApi } from './http.ts'
import { backendSocket } from './websocket.ts'
import type { Session } from '../types.ts'

export type SessionResponse = {
  agent_type: Session["mode"]
  session_id: string
  task_id: string | null
  task_run_source?: 'manual' | 'schedule' | null
  title: string
  created_at: string
  updated_at: string
  model: string
  provider_id: string
}

function metadata(value: SessionResponse) {
  const remote = {
    providerId: value.provider_id,
    model: value.model,
    updatedAt: value.updated_at,
    taskId: value.task_id,
    ...(value.task_run_source !== undefined ? { taskRunSource: value.task_run_source } : {}),
  }
  return {
    id: value.session_id,
    mode: value.agent_type,
    title: value.title,
    createdAt: Date.parse(value.created_at),
    remote,
  }
}

export async function persistSession(payload: Pick<SessionResponse, 'session_id' | 'agent_type' | 'provider_id' | 'model' | 'title'>) {
  const { session } = await backendSocket.request<{ session: SessionResponse }>('session.create', payload)
  return metadata(session)
}

const path = (id: string) => `/v1/sessions/${encodeURIComponent(id)}`

export function sessionFromResponse(row: SessionResponse): Session {
  return { ...metadata(row), draft: '', attachments: [], executionState: 'idle' }
}

export async function listSessions(signal?: AbortSignal): Promise<Session[]> {
  const rows = await httpApi.get<SessionResponse[]>('/v1/sessions?deletion_state=active', { signal })
  return rows.map(sessionFromResponse)
}

export async function getSession(id: string, signal?: AbortSignal) {
  return metadata(await httpApi.get<SessionResponse>(path(id), { signal }))
}

export async function renameSession(id: string, title: string) {
  return metadata(await httpApi.patch<SessionResponse>(path(id), { title }))
}

export function deleteSession(id: string) {
  return httpApi.delete<void>(path(id))
}
