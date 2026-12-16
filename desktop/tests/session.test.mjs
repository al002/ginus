import { createDrafts } from '../src/hooks/drafts.ts'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createSession, isEmptySession, listedSessions, nextSessionTitle, recentSessions, sessionSearchText } from '../src/types.ts'

test('recent sessions exclude task runs before limiting the list and keep drafts', () => {
  const task = { ...createSession(), remote: { taskId: 'task-1' } }
  const drafts = Array.from({ length: 21 }, () => ({ ...createSession(), draft: 'draft' }))
  const all = listedSessions([task, ...drafts])
  assert.ok(all.includes(task))
  assert.deepEqual(recentSessions([task, ...drafts]), drafts.slice(0, 20))
  assert.deepEqual(recentSessions([task]), [])
})

test('a new session is empty and therefore not listed', () => {
  const session = createSession()
  assert.equal(isEmptySession(session), true)
  assert.deepEqual(listedSessions([session]), [])
})

test('local drafts remain openable and searchable alongside saved sessions', () => {
  const drafts = createDrafts()
  const first = { ...createSession(), createdAt: Date.UTC(2025, 0) }
  const second = { ...createSession(), createdAt: Date.UTC(2024, 0) }
  drafts.write(first.id, 'hello')
  drafts.write(second.id, 'other')
  const snapshot = { ...first, draft: drafts.read(first.id) }
  const attachment = { ...second, attachments: [{ id: 'a', name: 'f.txt', size: 1 }] }
  const saved = { ...createSession(), remote: { updatedAt: '2020-01-01' } }
  assert.deepEqual(listedSessions([saved, snapshot, attachment, createSession()]), [snapshot, attachment, saved])
  assert.equal(sessionSearchText(snapshot).includes('hello'), true)
  drafts.write(second.id, '')
  assert.equal(drafts.read(first.id), 'hello')
})

test('the title comes from the first draft line and is bounded', () => {
  assert.equal(nextSessionTitle('', 'First line\nsecond line'), 'First line')
  assert.equal(nextSessionTitle('Kept', 'ignored'), 'Kept')
  const long = 'x'.repeat(300)
  assert.equal(nextSessionTitle('', long).length, 200)
  assert.equal(nextSessionTitle('  padded  ', 'ignored'), 'padded')
})

test('search covers the session title and draft', () => {
  const session = { ...createSession(), title: 'Alpha', draft: 'Beta' }
  assert.equal(sessionSearchText(session).includes('alpha'), true)
  assert.equal(sessionSearchText(session).includes('beta'), true)
})
