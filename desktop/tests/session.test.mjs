import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createSession, isEmptySession, isSavedSession, nextSessionTitle, sessionSearchText } from '../src/types.ts'

test('a new session is empty and therefore not listed', () => {
  const session = createSession()
  assert.equal(isEmptySession(session), true)
  assert.equal(isSavedSession(session), false)
})

test('sessions with content in any field are saved', () => {
  const message = { id: 'm1', role: 'user', content: 'hello' }
  assert.equal(isSavedSession({ ...createSession(), draft: '  x  ' }), true)
  assert.equal(isSavedSession({ ...createSession(), title: 'T' }), true)
  assert.equal(isSavedSession({ ...createSession(), messages: [message] }), true)
  assert.equal(isSavedSession({ ...createSession(), attachments: [{ id: 'a', name: 'f.txt', size: 1 }] }), true)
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
