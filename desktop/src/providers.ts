import { useReducer } from 'react'
import { HttpApiError, httpApi } from './api/http'

export type ProviderModel = { id: string; name: string; enabled: boolean }
export type Provider = {
  id: string
  name: string
  baseUrl: string
  apiKey: string
  enabled: boolean
  requiresKey: boolean
  models: ProviderModel[]
}
export type ModelChoice = { key: string; providerId: string; providerName: string; model: ProviderModel }
export type ProviderDetailStatus = 'idle' | 'loading' | 'loaded' | 'not-found' | 'error'

type ProviderResponse = {
  name: string
  base_url: string
  models: Array<{ name: string; enabled: boolean }>
  enabled: boolean
}

const catalog = [
  ['openai', 'OpenAI', 'https://api.openai.com/v1'],
  ['anthropic', 'Anthropic', 'https://api.anthropic.com'],
  ['google', 'Google Gemini', 'https://generativelanguage.googleapis.com/v1beta'],
  ['deepseek', 'DeepSeek', 'https://api.deepseek.com'],
  ['qwen', 'Qwen', 'https://dashscope.aliyuncs.com/compatible-mode/v1'],
  ['moonshot', 'Kimi', 'https://api.moonshot.cn/v1'],
  ['groq', 'Groq', 'https://api.groq.com/openai/v1'],
  ['mistral', 'Mistral', 'https://api.mistral.ai/v1'],
  ['ollama', 'Ollama', 'http://localhost:11434/v1'],
  ['custom', 'OpenAI Compatible', ''],
] as const

export function createProviders(): Provider[] {
  // Endpoint presets only. Models start empty and are added by the user.
  // TODO(providers): load the provider catalog/configuration from the backend.
  return catalog.map(([id, name, baseUrl]) => ({
    id, name, baseUrl, apiKey: '', enabled: false, requiresKey: id !== 'ollama',
    models: [],
  }))
}

export function modelKey(providerId: string, modelId: string) {
  return `${providerId}:${modelId}`
}

export function availableModels(providers: Provider[]): ModelChoice[] {
  return providers.filter((provider) => provider.enabled).flatMap((provider) =>
    provider.models.filter((model) => model.enabled).map((model) => ({
      key: modelKey(provider.id, model.id), providerId: provider.id, providerName: provider.name, model,
    })))
}

export type ProviderState = {
  providers: Provider[]
  defaultModel: string | null
  providerDetailStatus: Record<string, ProviderDetailStatus>
}
type ProviderAction =
  | { type: 'update'; id: string; patch: Partial<Provider> }
  | { type: 'default'; key: string }
  | { type: 'detail-loading'; id: string }
  | { type: 'detail-loaded'; id: string; detail: ProviderResponse }
  | { type: 'detail-not-found'; id: string }
  | { type: 'detail-error'; id: string }

export function providerReducer(state: ProviderState, action: ProviderAction): ProviderState {
  if (action.type === 'detail-loading' || action.type === 'detail-not-found' || action.type === 'detail-error') {
    const status = action.type.replace('detail-', '') as ProviderDetailStatus
    return { ...state, providerDetailStatus: { ...state.providerDetailStatus, [action.id]: status } }
  }
  if (action.type === 'detail-loaded') {
    const current = state.providers.find((provider) => provider.id === action.id)
    if (!current) return state
    const existingModels = new Map(current.models.map((model) => [model.name, model.id]))
    const provider = {
      ...current,
      baseUrl: action.detail.base_url,
      enabled: action.detail.enabled,
      models: action.detail.models.map((model) => ({
        id: existingModels.get(model.name) ?? `${action.id}:${model.name}`,
        name: model.name,
        enabled: model.enabled,
      })),
    }
    const providers = state.providers.map((item) => item.id === action.id ? provider : item)
    const defaultModel = availableModels(providers).some((choice) => choice.key === state.defaultModel) ? state.defaultModel : null
    return {
      ...state,
      providers,
      defaultModel,
      providerDetailStatus: { ...state.providerDetailStatus, [action.id]: 'loaded' },
    }
  }
  if (action.type === 'default') {
    return availableModels(state.providers).some((choice) => choice.key === action.key)
      ? { ...state, defaultModel: action.key }
      : state
  }
  const providers = state.providers.map((provider) => provider.id === action.id ? { ...provider, ...action.patch } : provider)
  // A removed/disabled default never remains selected, including across providers.
  const defaultModel = availableModels(providers).some((choice) => choice.key === state.defaultModel) ? state.defaultModel : null
  return { ...state, providers, defaultModel }
}

export function validBaseUrl(value: string) {
  try {
    const url = new URL(value)
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password
  } catch {
    return false
  }
}

export function useProviders() {
  // Deliberately session-only, including API keys: do not write secrets to localStorage.
  // TODO(credentials): read/write keys through the backend's secure credential store.
  // TODO(providers): persist edits, enabled flags and the default via configuration APIs.
  // TODO(provider-validation): validate credentials and discover models via the backend.
  const [{ providers, defaultModel, providerDetailStatus }, dispatch] = useReducer(providerReducer, null, () => ({
    providers: createProviders(),
    defaultModel: null,
    providerDetailStatus: {},
  }))

  function updateProvider(id: string, patch: Partial<Provider>) {
    dispatch({ type: 'update', id, patch })
  }

  function chooseDefault(key: string) {
    dispatch({ type: 'default', key })
  }

  async function loadProviderDetail(id: string) {
    const provider = providers.find((item) => item.id === id)
    if (!provider) return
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
    if (detail) dispatch({ type: 'detail-loaded', id, detail })
    else dispatch({ type: 'detail-not-found', id })
  }

  return { providers, defaultModel, providerDetailStatus, updateProvider, chooseDefault, loadProviderDetail }
}
