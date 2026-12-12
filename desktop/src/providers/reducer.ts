import { availableModels } from './catalog.ts'
import type { Provider, ProviderDetailStatus, ProviderResponse } from './types.ts'

export type ProviderState = {
  providers: Provider[]
  defaultModel: string | null
  providerDetailStatus: Record<string, ProviderDetailStatus>
}

export type ProviderAction =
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
