import { backendConfig } from './backend-config.ts'

export type ConnectionState = 'disconnected' | 'connecting' | 'connected' | 'reconnecting' | 'configuration-error'
export type ServerEvent = { type: string; [key: string]: unknown }
export type ReadyEvent = ServerEvent & { type: 'ready'; protocol_version: 1; server_id: string }

type PendingRequest = {
  command: string
  resolve: (payload: unknown) => void
  reject: (error: Error) => void
  timer: ReturnType<typeof setTimeout>
}

type ClientOptions = {
  url?: string
  heartbeatIntervalMs?: number
  heartbeatTimeoutMs?: number
  requestTimeoutMs?: number
  readyTimeoutMs?: number
}

export class WebSocketCommandError extends Error {
  code: string
  retryable: boolean

  constructor(code: string, message: string, retryable: boolean) {
    super(message)
    this.name = 'WebSocketCommandError'
    this.code = code
    this.retryable = retryable
  }
}

/** A single connection to the local Python service. Call start and stop with the owning lifecycle. */
export class GinusWebSocket {
  private socket: WebSocket | null = null
  private running = false
  private reconnectAttempts = 0
  private reconnectTimer: ReturnType<typeof setTimeout> | undefined
  private heartbeatTimer: ReturnType<typeof setTimeout> | undefined
  private readyTimer: ReturnType<typeof setTimeout> | undefined
  private pending = new Map<string, PendingRequest>()
  private eventListeners = new Set<(event: ServerEvent) => void>()
  private stateListeners = new Set<(state: ConnectionState) => void>()
  private readonly url: string
  private readonly heartbeatIntervalMs: number
  private readonly heartbeatTimeoutMs: number
  private readonly requestTimeoutMs: number
  private readonly readyTimeoutMs: number
  state: ConnectionState = 'disconnected'
  serverId: string | null = null

  constructor(options: ClientOptions = {}) {
    this.url = options.url ?? backendConfig().wsUrl
    this.heartbeatIntervalMs = options.heartbeatIntervalMs ?? 20_000
    this.heartbeatTimeoutMs = options.heartbeatTimeoutMs ?? 10_000
    this.requestTimeoutMs = options.requestTimeoutMs ?? 30_000
    this.readyTimeoutMs = options.readyTimeoutMs ?? 10_000
  }

  start() {
    if (this.running) return
    this.running = true
    this.connect()
  }

  stop() {
    this.running = false
    this.reconnectAttempts = 0
    clearTimeout(this.reconnectTimer)
    this.clearConnectionTimers()
    const socket = this.socket
    this.socket = null
    socket?.close()
    this.rejectPending(new Error('WebSocket stopped'))
    this.serverId = null
    this.setState('disconnected')
  }

  /** Restart the local connection without resetting the owning UI. */
  reconnect() {
    const wasRunning = this.running
    this.stop()
    if (wasRunning) this.start()
  }

  onStateChange(listener: (state: ConnectionState) => void) {
    this.stateListeners.add(listener)
    return () => { this.stateListeners.delete(listener) }
  }

  onEvent(listener: (event: ServerEvent) => void) {
    this.eventListeners.add(listener)
    return () => { this.eventListeners.delete(listener) }
  }

  request<T = unknown>(command: string, payload: unknown, timeoutMs = this.requestTimeoutMs): Promise<T> {
    const socket = this.socket
    if (this.state !== 'connected' || !socket || socket.readyState !== WebSocket.OPEN) {
      return Promise.reject(new Error('WebSocket is not connected'))
    }
    const requestId = crypto.randomUUID()
    return new Promise<T>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(requestId)
        reject(new Error(`WebSocket request timed out: ${command}`))
      }, timeoutMs)
      this.pending.set(requestId, { command, resolve: (value) => resolve(value as T), reject, timer })
      try {
        socket.send(JSON.stringify({ type: command, request_id: requestId, payload }))
      } catch (error) {
        clearTimeout(timer)
        this.pending.delete(requestId)
        reject(error instanceof Error ? error : new Error('WebSocket send failed'))
      }
    })
  }

  private connect() {
    if (!this.running) return
    const token = backendConfig().apiToken
    if (!token || !/^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$/.test(token)) {
      this.running = false
      this.setState('configuration-error')
      return
    }
    this.setState(this.reconnectAttempts ? 'reconnecting' : 'connecting')
    let socket: WebSocket
    try {
      socket = new WebSocket(this.url, ['ginus.v1', `auth.${token}`])
    } catch {
      this.scheduleReconnect()
      return
    }
    this.socket = socket
    this.readyTimer = setTimeout(() => socket.close(), this.readyTimeoutMs)
    socket.onopen = () => {
      if (socket.protocol !== 'ginus.v1') socket.close(4002, 'Invalid subprotocol')
    }
    socket.onmessage = (message) => {
      if (this.socket !== socket) return
      let event: ServerEvent
      try {
        const value: unknown = JSON.parse(message.data as string)
        if (!value || typeof value !== 'object' || typeof (value as ServerEvent).type !== 'string') throw new Error('Invalid event')
        event = value as ServerEvent
      } catch {
        socket.close(4002, 'Invalid server message')
        return
      }
      if (event.type === 'ready') {
        if (
          socket.protocol !== 'ginus.v1' ||
          this.state === 'connected' ||
          event.protocol_version !== 1 ||
          typeof event.server_id !== 'string'
        ) {
          socket.close(4002, 'Invalid ready message')
          return
        }
        clearTimeout(this.readyTimer)
        this.serverId = event.server_id
        this.reconnectAttempts = 0
        this.setState('connected')
        this.scheduleHeartbeat(socket)
      } else if (this.state !== 'connected') {
        socket.close(4002, 'Expected ready message')
        return
      }
      if ((event.type === 'ack' || event.type === 'error') && typeof event.request_id === 'string') {
        const pending = this.pending.get(event.request_id)
        if (pending && (event.type === 'error' || event.command === pending.command)) {
          clearTimeout(pending.timer)
          this.pending.delete(event.request_id)
          if (event.type === 'ack') pending.resolve(event.payload)
          else {
            const detail = event.error as { code?: unknown; message?: unknown; retryable?: unknown } | undefined
            pending.reject(new WebSocketCommandError(
              typeof detail?.code === 'string' ? detail.code : 'unknown_error',
              typeof detail?.message === 'string' ? detail.message : 'WebSocket command failed',
              detail?.retryable === true,
            ))
          }
        }
      }
      this.eventListeners.forEach((listener) => listener(event))
    }
    socket.onerror = () => { socket.close() }
    socket.onclose = () => {
      if (this.socket !== socket) return
      this.socket = null
      this.clearConnectionTimers()
      this.rejectPending(new Error('WebSocket disconnected'))
      this.serverId = null
      if (this.running) this.scheduleReconnect()
      else this.setState('disconnected')
    }
  }

  private scheduleHeartbeat(socket: WebSocket) {
    this.heartbeatTimer = setTimeout(() => {
      this.request<{ pong?: boolean }>('ping', {}, this.heartbeatTimeoutMs).then((payload) => {
        if (this.socket !== socket) return
        if (payload?.pong !== true) socket.close(4002, 'Invalid heartbeat response')
        else this.scheduleHeartbeat(socket)
      }).catch(() => {
        if (this.socket === socket) socket.close()
      })
    }, this.heartbeatIntervalMs)
  }

  private scheduleReconnect() {
    if (!this.running) return
    this.setState('reconnecting')
    const cap = Math.min(10_000, 1_000 * 2 ** Math.min(this.reconnectAttempts++, 4))
    const delay = 1_000 + Math.random() * (cap - 1_000)
    this.reconnectTimer = setTimeout(() => this.connect(), delay)
  }

  private clearConnectionTimers() {
    clearTimeout(this.readyTimer)
    clearTimeout(this.heartbeatTimer)
  }

  private rejectPending(error: Error) {
    for (const request of this.pending.values()) {
      clearTimeout(request.timer)
      request.reject(error)
    }
    this.pending.clear()
  }

  private setState(state: ConnectionState) {
    if (this.state === state) return
    this.state = state
    this.stateListeners.forEach((listener) => listener(state))
  }
}

export const backendSocket = new GinusWebSocket()

