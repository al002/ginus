import { useReducer } from 'react'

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

const catalog = [
  ['openai', 'OpenAI', 'https://api.openai.com/v1'],
  ['anthropic', 'Anthropic', 'https://api.anthropic.com'],
  ['google', 'Google Gemini', 'https://generativelanguage.googleapis.com/v1beta'],
  ['deepseek', 'DeepSeek', 'https://api.deepseek.com'],
  ['openrouter', 'OpenRouter', 'https://openrouter.ai/api/v1'],
  ['qwen', 'Qwen / 通义千问', 'https://dashscope.aliyuncs.com/compatible-mode/v1'],
  ['moonshot', 'Moonshot / Kimi', 'https://api.moonshot.cn/v1'],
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

export type ProviderState = { providers: Provider[]; defaultModel: string | null }
type ProviderAction =
  | { type: 'update'; id: string; patch: Partial<Provider> }
  | { type: 'default'; key: string }

export function providerReducer(state: ProviderState, action: ProviderAction): ProviderState {
  if (action.type === 'default') {
    return availableModels(state.providers).some((choice) => choice.key === action.key)
      ? { ...state, defaultModel: action.key }
      : state
  }
  const providers = state.providers.map((provider) => provider.id === action.id ? { ...provider, ...action.patch } : provider)
  // A removed/disabled default never remains selected, including across providers.
  const defaultModel = availableModels(providers).some((choice) => choice.key === state.defaultModel) ? state.defaultModel : null
  return { providers, defaultModel }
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
  const [{ providers, defaultModel }, dispatch] = useReducer(providerReducer, null, () => ({ providers: createProviders(), defaultModel: null }))

  function updateProvider(id: string, patch: Partial<Provider>) {
    dispatch({ type: 'update', id, patch })
  }

  function chooseDefault(key: string) {
    dispatch({ type: 'default', key })
  }

  return { providers, defaultModel, updateProvider, chooseDefault }
}
