declare global {
  interface Window {
    __GINUS_API_TOKEN__?: string | null
    __GINUS_WS__?: string
    __GINUS_HTTP__?: string
  }
}

// The defaults keep the UI usable when Vite runs without the Tauri host.
export function backendConfig() {
  return {
    apiToken: typeof window === 'undefined' ? null : window.__GINUS_API_TOKEN__ || null,
    wsUrl: (typeof window === 'undefined' ? undefined : window.__GINUS_WS__) || 'ws://127.0.0.1:8765/v1/ws',
    httpUrl: (typeof window === 'undefined' ? undefined : window.__GINUS_HTTP__) || 'http://127.0.0.1:8765',
  }
}
