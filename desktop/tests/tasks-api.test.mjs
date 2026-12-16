import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { createTask, deleteTask, listTaskSessionPage, listTasks, replaceTask, runTaskNow, setTaskEnabled } from '../src/api/tasks.ts'

const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
  delete globalThis.window
})

function backendTask(overrides = {}) {
  return {
    task_id: 'task-1', name: 'Daily notes', prompt: 'Summarize the day',
    provider_id: 'provider-1', model: 'model-a', agent_type: 'agent',
    frequency: 'daily', weekday: null, local_time: '09:00', timezone: 'Asia/Shanghai',
    enabled: true, next_run_at: '2026-12-17T01:00:00Z', last_launch_error: null,
    created_at: '2026-12-16T00:00:00Z', updated_at: '2026-12-16T00:00:00Z',
    ...overrides,
  }
}

const config = {
  name: 'Daily notes', prompt: 'Summarize the day', providerId: 'provider-1', model: 'model-a',
  agentType: 'agent', frequency: 'daily', weekday: null, localTime: '09:00', timezone: 'Asia/Shanghai', enabled: true,
}

test('maps task list and null next run values from the backend response', async t => {
  globalThis.window = { __GINUS_API_TOKEN__: 'test-token' }
  t.mock.method(globalThis, 'fetch', async () => Response.json([backendTask(), backendTask({ task_id: 'task-2', enabled: false, next_run_at: null })]))

  const tasks = await listTasks()
  assert.equal(tasks[0].id, 'task-1')
  assert.equal(tasks[0].providerId, 'provider-1')
  assert.equal(tasks[0].nextRunAt.toISOString(), '2026-12-17T01:00:00.000Z')
  assert.equal(tasks[1].nextRunAt, null)
  assert.equal(tasks[1].enabled, false)
})

test('uses create, replace, enabled and delete task endpoints', async t => {
  globalThis.window = { __GINUS_API_TOKEN__: 'test-token' }
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push({ path: new URL(url).pathname, method: init.method, body: init.body })
    if (init.method === 'DELETE') return new Response(null, { status: 204 })
    if (init.method === 'PATCH') return Response.json(backendTask({ enabled: false, next_run_at: null }))
    return Response.json(backendTask())
  })

  await createTask(config)
  await replaceTask('task-1', config)
  await setTaskEnabled('task-1', false)
  await deleteTask('task-1')

  assert.deepEqual(calls.map(({ path, method }) => [path, method]), [
    ['/v1/tasks', 'POST'],
    ['/v1/tasks/task-1', 'PUT'],
    ['/v1/tasks/task-1/enabled', 'PATCH'],
    ['/v1/tasks/task-1', 'DELETE'],
  ])
  assert.deepEqual(JSON.parse(calls[0].body), {
    name: config.name, prompt: config.prompt, provider_id: config.providerId, model: config.model,
    agent_type: config.agentType, frequency: config.frequency, weekday: null,
    local_time: config.localTime, timezone: config.timezone, enabled: true,
  })
  assert.deepEqual(JSON.parse(calls[2].body), { enabled: false })
})

test('loads task session history and maps the pagination cursor', async t => {
  globalThis.window = { __GINUS_API_TOKEN__: 'test-token' }
  let requestedPath = ''
  t.mock.method(globalThis, 'fetch', async url => {
    requestedPath = new URL(url).pathname + new URL(url).search
    return Response.json({
      items: [{
        session_id: 'session-1', task_id: 'task-1', task_run_source: 'schedule', title: 'Daily notes', agent_type: 'plan',
        provider_id: 'provider-1', model: 'model-a', created_at: '2026-12-16T01:00:00Z',
        updated_at: '2026-12-16T01:01:00Z', display_status: 'completed',
      }],
      next_cursor: 'cursor value',
    })
  })

  const page = await listTaskSessionPage('task-1')
  assert.equal(requestedPath, '/v1/tasks/task-1/sessions')
  assert.equal(page.items[0].session.id, 'session-1')
  assert.equal(page.items[0].session.mode, 'plan')
  assert.equal(page.items[0].session.remote.taskId, 'task-1')
  assert.equal(page.items[0].session.remote.taskRunSource, 'schedule')
  assert.equal(page.items[0].status, 'completed')
  assert.equal(new Date(page.items[0].session.createdAt).toISOString(), '2026-12-16T01:00:00.000Z')
  assert.equal(page.nextCursor, 'cursor value')

  await listTaskSessionPage('task-1', 'next cursor')
  assert.equal(requestedPath, '/v1/tasks/task-1/sessions?cursor=next%20cursor')
})

test('starts a task immediately and returns the accepted session id', async t => {
  globalThis.window = { __GINUS_API_TOKEN__: 'test-token' }
  let call
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    call = { path: new URL(url).pathname, method: init.method }
    return Response.json({ session_id: 'session-2', run_id: 'run-2', user_message_id: 'message-2', status: 'running' }, { status: 202 })
  })

  const accepted = await runTaskNow('task-1')
  assert.deepEqual(call, { path: '/v1/tasks/task-1/run', method: 'POST' })
  assert.equal(accepted.session_id, 'session-2')
  assert.equal(accepted.status, 'running')
})
