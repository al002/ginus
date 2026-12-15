import { httpApi } from '../api/http.ts'
import type { Provider, ProviderResponse } from './types.ts'

function payload(provider: Provider) {
  return {
    base_url: provider.baseUrl,
    models: provider.models.map(({ name, enabled }) => ({ name, enabled })),
    enabled: provider.enabled,
    // An empty key means that the user has not changed the stored secret.
    ...(provider.apiKey.trim() ? { api_key: provider.apiKey } : {}),
  }
}

export function listProviders(signal?: AbortSignal) {
  return httpApi.get<ProviderResponse[]>('/v1/providers', { signal })
}

export function saveProvider(provider: Provider) {
  const body = payload(provider)
  return provider.providerId
    ? httpApi.patch<ProviderResponse>(`/v1/providers/${encodeURIComponent(provider.name)}`, body)
    : httpApi.post<ProviderResponse>('/v1/providers', { name: provider.name, ...body })
}
