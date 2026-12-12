import type { ModelChoice, Provider } from './types.ts'

/**
 * Endpoint presets. Models start empty and are added by the user; a preset is
 * only a starting point, never a claim about what the backend already knows.
 */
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
  // TODO(providers): load the provider catalog/configuration from the backend.
  return catalog.map(([id, name, baseUrl]) => ({
    id, name, baseUrl, apiKey: '', enabled: false, requiresKey: id !== 'ollama',
    models: [],
  }))
}

/**
 * Selection keys are built from the model *name*, because names are unique
 * within a provider and survive a reload; client-side UUIDs and backend row
 * ids do neither, which would make a saved session point at a model that no
 * longer resolves after the next launch.
 */
export function modelKey(providerId: string, modelName: string) {
  return `${providerId}:${modelName}`
}

export function availableModels(providers: Provider[]): ModelChoice[] {
  return providers.filter((provider) => provider.enabled).flatMap((provider) =>
    provider.models.filter((model) => model.enabled).map((model) => ({
      key: modelKey(provider.id, model.name), providerId: provider.id, providerName: provider.name, model,
    })))
}

export function validBaseUrl(value: string) {
  try {
    const url = new URL(value)
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password
  } catch {
    return false
  }
}
