import { backendConfig } from './backend-config.ts'

export class HttpApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, detail: unknown) {
    super(`HTTP request failed (${status})`)
    this.name = 'HttpApiError'
    this.status = status
    this.detail = detail
  }
}

type JsonRequestOptions = Omit<RequestInit, 'body' | 'method'>

export class HttpApi {
  async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const { apiToken, httpUrl } = backendConfig()
    const base = new URL(httpUrl)
    if (!path.startsWith('/') || path.startsWith('//')) throw new Error('API path must start with a single /')
    const url = new URL(path, base)
    if (url.origin !== base.origin) throw new Error('API path must use the backend origin')
    if (!apiToken && url.pathname !== '/v1/health') throw new Error('Backend API token is unavailable')

    const headers = new Headers(init.headers)
    if (apiToken) headers.set('Authorization', `Bearer ${apiToken}`)
    const response = await fetch(url, { ...init, headers })
    const body = await response.text()
    let data: unknown = undefined
    if (body) {
      try { data = JSON.parse(body) } catch { data = body }
    }
    if (!response.ok) throw new HttpApiError(response.status, data)
    return data as T
  }

  get<T>(path: string, options?: JsonRequestOptions) {
    return this.request<T>(path, { ...options, method: 'GET' })
  }

  post<T>(path: string, body?: unknown, options?: JsonRequestOptions) {
    return this.json<T>('POST', path, body, options)
  }

  put<T>(path: string, body?: unknown, options?: JsonRequestOptions) {
    return this.json<T>('PUT', path, body, options)
  }

  patch<T>(path: string, body?: unknown, options?: JsonRequestOptions) {
    return this.json<T>('PATCH', path, body, options)
  }

  delete<T>(path: string, options?: JsonRequestOptions) {
    return this.request<T>(path, { ...options, method: 'DELETE' })
  }

  private json<T>(method: string, path: string, body: unknown, options?: JsonRequestOptions) {
    const headers = new Headers(options?.headers)
    if (body !== undefined) headers.set('Content-Type', 'application/json')
    return this.request<T>(path, { ...options, method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  }
}

export const httpApi = new HttpApi()
