import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { GinusWebSocket, WebSocketCommandError } from '../src/api/websocket.ts'

class FakeSocket {
  static OPEN = 1
  static instances = []
  readyState = FakeSocket.OPEN
  sent = []
  protocol = 'ginus.v1'
  constructor(url, protocols) { this.url = url; this.protocols = protocols; FakeSocket.instances.push(this) }
  send(data) { this.sent.push(JSON.parse(data)) }
  close() {
    if (this.readyState === 3) return
    this.readyState = 3
    this.onclose?.()
  }
  receive(event) { this.onmessage?.({ data: JSON.stringify(event) }) }
}

globalThis.WebSocket = FakeSocket
const clients = []
afterEach(() => {
  clients.splice(0).forEach((client) => client.stop())
  FakeSocket.instances = []
  delete globalThis.window
})

function setup(options = {}) {
  globalThis.window ??= {}
  globalThis.window.__GINUS_API_TOKEN__ ??= 'test-sidecar-token'
  const client = new GinusWebSocket(options)
  clients.push(client)
  client.start()
  const socket = FakeSocket.instances.at(-1)
  socket.receive({ type: 'ready', protocol_version: 1, server_id: 'server-1' })
  return { client, socket }
}

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

test('uses the WebSocket URL injected into the window', () => {
  globalThis.window = { __GINUS_WS__: 'ws://127.0.0.1:9876/v1/ws' }
  const { socket } = setup()
  assert.equal(socket.url, 'ws://127.0.0.1:9876/v1/ws')
  assert.deepEqual(socket.protocols, ['ginus.v1', 'auth.test-sidecar-token'])
})

test('matches acknowledgements and errors to requests and rejects pending requests on disconnect', async () => {
  const { client, socket } = setup()
  const first = client.request('debug.send', { text: 'hello' })
  const second = client.request('session.create', {})
  const [a, b] = socket.sent
  socket.receive({ type: 'ack', request_id: b.request_id, command: b.type, payload: { id: 1 } })
  socket.receive({ type: 'error', request_id: a.request_id, error: { code: 'invalid_command', message: 'invalid', retryable: false } })
  assert.deepEqual(await second, { id: 1 })
  await assert.rejects(first, (error) => error instanceof WebSocketCommandError && error.code === 'invalid_command')
  const pending = client.request('debug.send', {})
  socket.close()
  await assert.rejects(pending, /disconnected/)
  assert.equal(client.state, 'reconnecting')
})

test('sends heartbeat, accepts its matching pong, then reconnects on timeout', async () => {
  const { client, socket } = setup({ heartbeatIntervalMs: 10, heartbeatTimeoutMs: 30 })
  await delay(20)
  const ping = socket.sent[0]
  assert.equal(ping.type, 'ping')
  assert.deepEqual(ping.payload, {})
  socket.receive({ type: 'ack', request_id: ping.request_id, command: 'ping', payload: { pong: true } })
  await delay(60)
  assert.equal(socket.sent.length, 2)
  assert.equal(client.state, 'reconnecting')
})

test('requires a compatible ready frame and stop prevents reconnect', () => {
  globalThis.window = { __GINUS_API_TOKEN__: 'test-sidecar-token' }
  const client = new GinusWebSocket()
  clients.push(client)
  client.start()
  const socket = FakeSocket.instances.at(-1)
  socket.receive({ type: 'ready', protocol_version: 2, server_id: 'server-1' })
  assert.equal(client.state, 'reconnecting')
  client.stop()
  assert.equal(client.state, 'disconnected')
})

test('rejects missing or invalid token without attempting to connect', () => {
  for (const token of [undefined, 'bad token', 'bad@token']) {
    globalThis.window = { __GINUS_API_TOKEN__: token }
    const client = new GinusWebSocket()
    clients.push(client)
    client.start()
    assert.equal(client.state, 'configuration-error')
    assert.equal(FakeSocket.instances.length, 0)
  }
})

test('rejects a server that does not select the fixed subprotocol', () => {
  globalThis.window = { __GINUS_API_TOKEN__: 'test-sidecar-token' }
  const client = new GinusWebSocket()
  clients.push(client)
  client.start()
  const socket = FakeSocket.instances.at(-1)
  socket.protocol = ''
  socket.onopen()
  assert.equal(client.state, 'reconnecting')
})

test('sends the current token again on reconnect', async () => {
  const { client, socket } = setup()
  globalThis.window.__GINUS_API_TOKEN__ = 'new-token'
  socket.close()
  await delay(1100)
  assert.equal(client.state, 'reconnecting')
  assert.deepEqual(FakeSocket.instances.at(-1).protocols, ['ginus.v1', 'auth.new-token'])
})
