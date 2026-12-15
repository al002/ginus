import test from 'node:test'
import assert from 'node:assert/strict'
import { conversationReducer, createConversationState } from '../src/conversation/reducer.ts'

for (const snapshot of [false, true]) {
  test('cancelled text replaces stream once via ' + (snapshot ? 'snapshot' : 'live event'), () => {
    const delta = { type: 'message.delta', event: { session_id: 's', run_id: 'r', delta: '你好', index: 0 } }
    const state = conversationReducer(createConversationState('s'), delta)
    const message = { role: 'assistant', message_id: 'm', run_id: 'r', seq: 2, status: 'cancelled', content: [{ type: 'text', text: '你好' }] }
    const result = conversationReducer(state, snapshot
      ? { type: 'snapshot.received', event: { session_id: 's', messages: [message], revision: 2, active_run: null } }
      : { type: 'message.appended', event: { session_id: 's', message } })
    assert.deepEqual(result.messages.map(m => [m.text, m.status]), [['你好', 'cancelled']])
    assert.equal(conversationReducer(result, delta), result)
  })
}

test('resume replaces the stopped answer in place without repeating the question', () => {
  const question = { role: 'user', message_id: 'q', seq: 1, text: 'first' }
  const stopped = { role: 'assistant', message_id: 'm', run_id: 'r', seq: 2, status: 'cancelled' }
  const later = { ...question, message_id: 'q2', seq: 3, text: 'later' }
  const snapshot = { type: 'snapshot.received', event: { session_id: 's', messages: [question, stopped, later], revision: 3, active_run: null } }
  let state = conversationReducer(createConversationState('s'), snapshot)
  state = conversationReducer(state, { type: 'run.status', event: { session_id: 's', run_id: 'r', phase: 'running' } })
  state = conversationReducer(state, { type: 'message.delta', event: { session_id: 's', run_id: 'r', delta: 'new', index: 0 } })
  assert.deepEqual(state.messages.map(m => m.text), ['first', 'new'])
  const message = { ...stopped, message_id: 'done', seq: 5, status: 'complete', content: [{ type: 'text', text: 'new reply' }] }
  state = conversationReducer(state, { type: 'message.appended', event: { session_id: 's', message } })
  assert.deepEqual(state.messages.map(m => m.text), ['first', 'new reply'])
  assert.equal(state.revision, 5)
  const offline = conversationReducer(createConversationState('s'), snapshot)
  const reconnected = conversationReducer(offline, { type: 'snapshot.received', event: {
    session_id: 's', messages: [{ ...question, seq: 4 }, message], revision: 5, active_run: null,
  } })
  assert.deepEqual(reconnected.messages.map(m => m.text), ['first', 'new reply'])
})

test('editing rewrites the question and drops the later turns before streaming', () => {
  const question = { role: 'user', message_id: 'q', seq: 1, text: 'old' }
  const state = conversationReducer(createConversationState('s'), { type: 'snapshot.received', event: {
    session_id: 's', messages: [question, { ...question, message_id: 'later', seq: 2 }], revision: 2, active_run: null,
  } })
  const event = { session_id: 's', message: { ...question, seq: 3, text: 'edited' }, run_id: 'r' }
  const edited = conversationReducer(state, { type: 'message.replaced', event })
  assert.deepEqual(edited.messages.map(m => m.text), ['edited', ''])
  assert.equal(edited.activeRun.runId, 'r')
  assert.equal(conversationReducer(edited, { type: 'message.replaced', event }), edited)
})

test('a burst preserves per-run order, deduplication and session isolation', () => {
  const delta = (index, text, run = 'r', session = 's') =>
    ({ session_id: session, run_id: run, index, delta: text })
  const initial = conversationReducer(createConversationState('s'), { type: 'message.delta', event: delta(1, 'A') })
  const events = [delta(1, 'duplicate'), delta(2, 'B'), delta(0, 'x', 'other'),
    delta(2, 'duplicate'), delta(3, 'foreign', 'r', 'elsewhere'), delta(3, 'C')]
  const result = conversationReducer(initial, { type: 'message.batch', events })
  assert.deepEqual(result.messages.map(m => m.text), ['ABC', 'x'])
  assert.deepEqual(result.streamIndexes, { r: 3, other: 0 })
  assert.equal(conversationReducer(result, { type: 'message.batch', events }), result)
})
