import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { HttpApiError, httpApi } from '../api/http.ts'
import { createProviders } from './catalog.ts'
import { listProviders, saveProvider } from './api.ts'
import { providerReducer, type ProviderState } from './reducer.ts'
import type { Provider, ProviderDetailStatus, ProviderResponse } from './types.ts'

function createInitialState(): ProviderState {
  return { providers: createProviders(), defaultModel: null, providerDetailStatus: {} }
}

export function useProviders(connected: boolean) {
  const [state, dispatch] = useReducer(providerReducer, null, createInitialState)
  const [serviceError, setServiceError] = useState(false)
  const stateRef = useRef(state)
  useEffect(() => { stateRef.current = state }, [state])
  // Tracked separately from reducer state so a response that started before an
  // edit never overwrites that edit when it lands.
  const dirty = useRef(new Map<string, Set<keyof Provider>>())
  const [initialized, setInitialized] = useState(false)
  const deferredSaves = useRef(new Set<string>())
  const saveTimers = useRef(new Map<string, ReturnType<typeof setTimeout>>())
  const saveQueues = useRef(new Map<string, Promise<void>>())

  useEffect(() => {
    if (!connected || initialized) return
    const controller = new AbortController()
    listProviders(controller.signal).then(details => {
      if (controller.signal.aborted) return
      setInitialized(true)
      setServiceError(false)
      dispatch({ type: 'loaded', details, dirty: new Map(dirty.current) })
    }).catch(() => {
      if (!controller.signal.aborted) setServiceError(true)
    })
    return () => controller.abort()
  }, [connected, initialized])

  useEffect(() => () => {
    for (const timer of saveTimers.current.values()) clearTimeout(timer)
  }, [])

  const persistProvider = useCallback((provider: Provider) => {
    const queued = saveQueues.current.get(provider.id) ?? Promise.resolve()
    const next = queued.catch(() => undefined).then(async () => {
      // Read the newest snapshot when the queue reaches the request. This
      // coalesces edits made while an earlier create/update was in flight.
      const latest = stateRef.current.providers.find((item) => item.id === provider.id) ?? provider
      try {
        const detail = await saveProvider(latest)
        dispatch({ type: 'saved', submitted: latest, detail })
      } catch {
        // Keep the optimistic editor state, but expose the failed persistence
        // through the existing provider detail status when the editor is open.
        dispatch({ type: 'detail-error', id: latest.id })
      }
    }).finally(() => {
      if (saveQueues.current.get(provider.id) === next) saveQueues.current.delete(provider.id)
    })
    saveQueues.current.set(provider.id, next)
  }, [])

  // Until the list resolves, a preset may actually be an existing provider.
  // Wait for its identity and untouched fields before choosing POST or PATCH.
  useEffect(() => {
    if (!initialized || !connected) return
    for (const id of deferredSaves.current) {
      const provider = stateRef.current.providers.find(item => item.id === id)
      if (provider) persistProvider(provider)
    }
    deferredSaves.current.clear()
  }, [initialized, connected, persistProvider])

  const updateProvider = useCallback((id: string, patch: Partial<Provider>) => {
    const fields = new Set(dirty.current.get(id))
    for (const field of Object.keys(patch) as (keyof Provider)[]) fields.add(field)
    dirty.current.set(id, fields)
    dispatch({ type: 'update', id, patch })
    const provider = stateRef.current.providers.find((item) => item.id === id)
    if (!provider) return
    if (!initialized || !connected) {
      deferredSaves.current.add(id)
      return
    }
    const timer = saveTimers.current.get(id)
    if (timer) clearTimeout(timer)
    saveTimers.current.set(id, setTimeout(() => {
      saveTimers.current.delete(id)
      persistProvider({ ...provider, ...patch })
    }, 300))
  }, [persistProvider, initialized, connected])

  const chooseDefault = useCallback((key: string) => {
    dispatch({ type: 'default', key })
  }, [])

  const loadProviderDetail = useCallback(async (id: string) => {
    const provider = state.providers.find((item) => item.id === id)
    if (!provider) return
    const status: ProviderDetailStatus | undefined = state.providerDetailStatus[id]
    // Load once per open editor; retry only after a transient failure.
    if (status === 'loading' || status === 'loaded' || status === 'not-found') return
    dispatch({ type: 'detail-loading', id })
    let detail: ProviderResponse | undefined
    const lookupNames = [...new Set([provider.id, provider.name])]
    for (const name of lookupNames) {
      try {
        detail = await httpApi.get<ProviderResponse>(`/v1/providers/${encodeURIComponent(name)}`)
        break
      } catch (error) {
        if (error instanceof HttpApiError && error.status === 404) continue
        dispatch({ type: 'detail-error', id })
        return
      }
    }
    if (detail) dispatch({ type: 'detail-loaded', id, detail, dirty: dirty.current.has(id) })
    else dispatch({ type: 'detail-not-found', id })
  }, [state.providers, state.providerDetailStatus])

  return {
    providers: state.providers,
    defaultModel: state.defaultModel,
    providerDetailStatus: state.providerDetailStatus,
    serviceError,
    updateProvider,
    chooseDefault,
    loadProviderDetail,
  }
}
