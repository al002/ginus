import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createSession, isEmptySession, isSavedSession, nextSessionTitle, sessionSearchText } from '../src/types.ts'

test('a new session is empty and therefore not listed', () => {
  const session = createSession()
  assert.equal(isEmptySession(session), true)
  assert.equal(isSavedSession(session), false)
})

test('drafts stay hidden until the server confirms creation', () => {
  const draft = { ...createSession(), draft: 'hello', attachments: [{ id: 'a', name: 'f.txt', size: 1 }] }
  assert.equal(isSavedSession(draft), false)
  assert.equal(isSavedSession({ ...draft, executionState: 'creating' }), false)
  const remote = { providerId: 'provider', model: 'model', updatedAt: '2026-01-01T00:00:00Z' }
  assert.equal(isSavedSession({ ...draft, title: 'hello', remote }), true)
})

test('the title comes from the first draft line and is bounded', () => {
  assert.equal(nextSessionTitle('', 'First line\nsecond line'), 'First line')
  assert.equal(nextSessionTitle('Kept', 'ignored'), 'Kept')
  const long = 'x'.repeat(300)
  assert.equal(nextSessionTitle('', long).length, 200)
  assert.equal(nextSessionTitle('  padded  ', 'ignored'), 'padded')
})

test('search covers content inside structured messages', () => {
  const session = { ...createSession(), title: 'Alpha', messages: [{ id: 'm', role: 'user', content: 'Beta' }] }
  assert.equal(sessionSearchText(session).includes('alpha'), true)
  assert.equal(sessionSearchText(session).includes('beta'), true)
})
