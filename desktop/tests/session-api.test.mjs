import { test } from 'node:test'
import assert from 'node:assert/strict'
import { backendSocket } from '../src/api/websocket.ts'
import { persistSession, listSessions, getSession, renameSession, deleteSession } from '../src/api/sessions.ts'

test('session metadata requests preserve draft fields and never create a session', async t => {
  globalThis.window = { __GINUS_API_TOKEN__: 'test' }
  t.after(() => { delete globalThis.window })
  const row = { agent_type: 'plan', session_id: 'abc', task_id: 'task-1', title: 'First', provider_id: 'provider', model: 'model', created_at: '2026-01-01T00:00:00Z' }
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push([init.method, url.pathname + url.search, init.body])
    if (init.method === 'DELETE') return new Response(null, { status: 204 })
    if (init.method === 'PATCH') return Response.json({ ...row, title: 'Second' })
    return Response.json(url.search ? [row] : row)
  })
  const [session] = await listSessions()
  assert.equal(session.mode, 'plan')
  assert.equal(session.remote.model, 'model')
  assert.equal(session.remote.taskId, 'task-1')
  assert.equal(session.createdAt, Date.parse(row.created_at))
  const opened = { ...session, draft: 'draft', ...await getSession(session.id) }
  const updated = { ...opened, ...await renameSession(session.id, 'Second') }
  assert.equal(updated.draft, 'draft')
  assert.equal(updated.remote.taskId, 'task-1')
  assert.equal(updated.title, 'Second')
  await deleteSession(session.id)
  assert.deepEqual(calls, [
    ['GET', '/v1/sessions?deletion_state=active', undefined],
    ['GET', '/v1/sessions/abc', undefined],
    ['PATCH', '/v1/sessions/abc', '{"title":"Second"}'],
    ['DELETE', '/v1/sessions/abc', undefined],
  ])
})

test('session.create restores the same metadata as the session list', async t => {
  const payload = { session_id: 'abc', agent_type: 'ask', provider_id: 'provider', model: 'model', title: 'Question' }
  const timestamp = '2026-01-01T00:00:00Z'
  t.mock.method(backendSocket, 'request', async (command, body) => {
    assert.equal(command, 'session.create')
    assert.deepEqual(body, payload)
    return { session: { ...body, task_id: null, created_at: timestamp, updated_at: timestamp } }
  })
  assert.deepEqual(await persistSession(payload), {
    id: 'abc', title: 'Question', mode: 'ask', createdAt: Date.parse(timestamp),
    remote: { providerId: 'provider', model: 'model', updatedAt: timestamp, taskId: null },
  })
})
