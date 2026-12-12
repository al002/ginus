import { useCallback, useReducer, useRef } from 'react'
import { HttpApiError, httpApi } from '../api/http.ts'
import { createProviders } from './catalog.ts'
import { providerReducer, type ProviderState } from './reducer.ts'
import type { Provider, ProviderDetailStatus, ProviderResponse } from './types.ts'

function createInitialState(): ProviderState {
  return { providers: createProviders(), defaultModel: null, providerDetailStatus: {} }
}

export function useProviders() {
  // Deliberately session-only, including API keys: do not write secrets to localStorage.
  // TODO(credentials): read/write keys through the backend's secure credential store.
  // TODO(providers): persist edits, enabled flags and the default via configuration APIs.
  // TODO(provider-validation): validate credentials and discover models via the backend.
  const [state, dispatch] = useReducer(providerReducer, null, createInitialState)
  // Tracked separately from reducer state so a response that started before an
  // edit never overwrites that edit when it lands.
  const dirty = useRef(new Set<string>())

  const updateProvider = useCallback((id: string, patch: Partial<Provider>) => {
    dirty.current.add(id)
    dispatch({ type: 'update', id, patch })
  }, [])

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
    updateProvider,
    chooseDefault,
    loadProviderDetail,
  }
}
