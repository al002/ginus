import { httpApi } from './http.ts'
import { sessionFromResponse, type SessionResponse } from './sessions.ts'
import type { Automation, AutomationConfig, Frequency } from '../automations.ts'

type TaskResponse = TaskPayload & {
  task_id: string
  next_run_at: string | null
  last_launch_error: string | null
  created_at: string
  updated_at: string
}

type TaskPayload = {
  name: string
  prompt: string
  provider_id: string
  model: string
  agent_type: AutomationConfig['agentType']
  frequency: Frequency
  weekday: number | null
  local_time: string
  timezone: string
  enabled: boolean
}

type TaskSessionsResponse = {
  items: Array<SessionResponse & { display_status: string }>
  next_cursor: string | null
}

export function automationFromTask(task: TaskResponse): Automation {
  return {
    id: task.task_id,
    name: task.name,
    prompt: task.prompt,
    providerId: task.provider_id,
    model: task.model,
    agentType: task.agent_type,
    frequency: task.frequency,
    weekday: task.weekday,
    localTime: task.local_time,
    timezone: task.timezone,
    enabled: task.enabled,
    nextRunAt: task.next_run_at ? new Date(task.next_run_at) : null,
  }
}

export function taskPayload(config: AutomationConfig): TaskPayload {
  return {
    name: config.name,
    prompt: config.prompt,
    provider_id: config.providerId,
    model: config.model,
    agent_type: config.agentType,
    frequency: config.frequency,
    weekday: config.weekday,
    local_time: config.localTime,
    timezone: config.timezone,
    enabled: config.enabled,
  }
}

export async function listTasks(signal?: AbortSignal) {
  const tasks = await httpApi.get<TaskResponse[]>('/v1/tasks', { signal })
  return tasks.map(automationFromTask)
}

export async function createTask(config: AutomationConfig) {
  return automationFromTask(await httpApi.post<TaskResponse>('/v1/tasks', taskPayload(config)))
}

export async function replaceTask(taskId: string, config: AutomationConfig) {
  return automationFromTask(await httpApi.put<TaskResponse>(taskPath(taskId), taskPayload(config)))
}

export async function setTaskEnabled(taskId: string, enabled: boolean) {
  return automationFromTask(await httpApi.patch<TaskResponse>(`${taskPath(taskId)}/enabled`, { enabled }))
}

export function runTaskNow(taskId: string) {
  return httpApi.post<{ session_id: string; run_id: string; user_message_id: string; status: 'running' }>(`${taskPath(taskId)}/run`)
}

export function deleteTask(taskId: string) {
  return httpApi.delete<void>(taskPath(taskId))
}

export async function listTaskSessionPage(taskId: string, cursor?: string, signal?: AbortSignal) {
  const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''
  const page = await httpApi.get<TaskSessionsResponse>(`${taskPath(taskId)}/sessions${query}`, { signal })
  return {
    items: page.items.map(run => ({ session: sessionFromResponse(run), status: run.display_status })),
    nextCursor: page.next_cursor,
  }
}

function taskPath(taskId: string) {
  return `/v1/tasks/${encodeURIComponent(taskId)}`
}
