import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { HttpApi, HttpApiError } from '../src/api/http.ts'

const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
  delete globalThis.window
})

test('uses injected URL and token for JSON requests', async () => {
  globalThis.window = { __GINUS_HTTP__: 'http://127.0.0.1:9876', __GINUS_API_TOKEN__: 'test-token' }
  let captured
  globalThis.fetch = async (url, init) => {
    captured = { url: url.toString(), ...init }
    return new Response(JSON.stringify({ id: 1 }), { status: 200 })
  }
  const result = await new HttpApi().post('/v1/providers', { name: 'test' })
  assert.deepEqual(result, { id: 1 })
  assert.equal(captured.url, 'http://127.0.0.1:9876/v1/providers')
  assert.equal(captured.method, 'POST')
  assert.equal(captured.headers.get('authorization'), 'Bearer test-token')
  assert.equal(captured.headers.get('content-type'), 'application/json')
  assert.deepEqual(JSON.parse(captured.body), { name: 'test' })
})

test('exposes errors, supports empty responses, and refuses external URLs', async () => {
  globalThis.window = { __GINUS_API_TOKEN__: 'test-token' }
  const api = new HttpApi()
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'invalid' }), { status: 401 })
  await assert.rejects(api.get('/v1/config'), (error) => error instanceof HttpApiError && error.status === 401 && error.detail.detail === 'invalid')
  globalThis.fetch = async () => new Response(null, { status: 204 })
  assert.equal(await api.delete('/v1/item'), undefined)
  await assert.rejects(api.get('//example.com/'), /single/)
  await assert.rejects(api.get('/\\example.com/'), /backend origin/)
})

test('allows health without token but rejects protected requests before fetching', async () => {
  globalThis.window = {}
  let calls = 0
  globalThis.fetch = async () => { calls++; return new Response('{"ready":true}') }
  const api = new HttpApi()
  assert.deepEqual(await api.get('/v1/health'), { ready: true })
  await assert.rejects(api.get('/v1/config'), /token is unavailable/)
  assert.equal(calls, 1)
})
