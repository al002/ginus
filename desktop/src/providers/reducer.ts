import { availableModels } from './catalog.ts'
import type { Provider, ProviderDetailStatus, ProviderResponse } from './types.ts'

export type ProviderState = {
  providers: Provider[]
  defaultModel: string | null
  providerDetailStatus: Record<string, ProviderDetailStatus>
}

export type ProviderAction =
  | { type: 'loaded'; details: ProviderResponse[] }
  | { type: 'saved'; id: string; detail: ProviderResponse }
  | { type: 'update'; id: string; patch: Partial<Provider> }
  | { type: 'default'; key: string }
  | { type: 'detail-loading'; id: string }
  | { type: 'detail-loaded'; id: string; detail: ProviderResponse; dirty: boolean }
  | { type: 'detail-not-found'; id: string }
  | { type: 'detail-error'; id: string }

function selectableDefault(providers: ProviderState['providers'], defaultModel: string | null) {
  // A removed, disabled or reloaded-away default must never stay selected.
  return availableModels(providers).some((choice) => choice.key === defaultModel) ? defaultModel : null
}

export function providerReducer(state: ProviderState, action: ProviderAction): ProviderState {
  if (action.type === 'loaded') {
    const byName = new Map(action.details.map((detail) => [detail.name.toLocaleLowerCase(), detail]))
    const providers = state.providers.map((provider) => {
      const detail = byName.get(provider.name.toLocaleLowerCase()) ?? byName.get(provider.id.toLocaleLowerCase())
      if (!detail) return provider
      return mergeProvider(provider, detail)
    })
    const known = new Set(providers.map((provider) => provider.providerId).filter(Boolean))
    for (const detail of action.details) {
      if (!known.has(detail.provider_id)) providers.push(createBackendProvider(detail))
    }
    return { ...state, providers, defaultModel: selectableDefault(providers, state.defaultModel) }
  }
  if (action.type === 'saved') {
    const providers = state.providers.map((provider) => provider.id === action.id ? mergeProvider(provider, action.detail) : provider)
    return { ...state, providers, defaultModel: selectableDefault(providers, state.defaultModel) }
  }
  if (action.type === 'detail-loading' || action.type === 'detail-not-found' || action.type === 'detail-error') {
    const status = action.type.slice('detail-'.length) as ProviderDetailStatus
    return { ...state, providerDetailStatus: { ...state.providerDetailStatus, [action.id]: status } }
  }
  if (action.type === 'detail-loaded') {
    const status = { ...state.providerDetailStatus, [action.id]: 'loaded' as const }
    const current = state.providers.find((provider) => provider.id === action.id)
    if (!current) return { ...state, providerDetailStatus: status }
    // Local edits made while the request was in flight are newer than the
    // response; do not let a slow read overwrite what the user just typed.
    if (action.dirty) return { ...state, providerDetailStatus: status }
    const existingModels = new Map(current.models.map((model) => [model.name, model.id]))
    const providers = state.providers.map((provider) => provider.id === action.id ? {
      ...provider,
      providerId: action.detail.provider_id,
      baseUrl: action.detail.base_url,
      enabled: action.detail.enabled,
      models: action.detail.models.map((model) => ({
        id: existingModels.get(model.name) ?? `${action.id}:${model.name}`,
        name: model.name,
        enabled: model.enabled,
      })),
    } : provider)
    return {
      ...state,
      providers,
      defaultModel: selectableDefault(providers, state.defaultModel),
      providerDetailStatus: status,
    }
  }
  if (action.type === 'default') {
    return availableModels(state.providers).some((choice) => choice.key === action.key)
      ? { ...state, defaultModel: action.key }
      : state
  }
  const providers = state.providers.map((provider) => provider.id === action.id ? { ...provider, ...action.patch } : provider)
  return { ...state, providers, defaultModel: selectableDefault(providers, state.defaultModel) }
}

function mergeProvider(provider: ProviderState['providers'][number], detail: ProviderResponse) {
  const existingModels = new Map(provider.models.map((model) => [model.name, model.id]))
  return {
    ...provider,
    providerId: detail.provider_id,
    name: detail.name,
    baseUrl: detail.base_url,
    enabled: detail.enabled,
    models: detail.models.map((model) => ({ id: existingModels.get(model.name) ?? `${provider.id}:${model.name}`, name: model.name, enabled: model.enabled })),
  }
}

function createBackendProvider(detail: ProviderResponse): ProviderState['providers'][number] {
  return {
    id: `backend-${detail.provider_id}`,
    providerId: detail.provider_id,
    name: detail.name,
    baseUrl: detail.base_url,
    apiKey: '',
    enabled: detail.enabled,
    requiresKey: true,
    models: detail.models.map((model) => ({ id: `backend-${detail.provider_id}:${model.name}`, name: model.name, enabled: model.enabled })),
  }
}
