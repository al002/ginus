/** Domain types shared by the provider catalog, reducer and settings UI. */

export type ProviderModel = { id: string; name: string; enabled: boolean }

export type Provider = {
  /** Stable client-side identity derived from the preset (or from the backend name). */
  id: string
  name: string
  /** Backend-assigned identity, present once the provider exists in the local service. */
  providerId?: string
  baseUrl: string
  apiKey: string
  enabled: boolean
  requiresKey: boolean
  models: ProviderModel[]
}

export type ModelChoice = {
  /** Stable selection key: `${providerId}:${modelName}`. */
  key: string
  providerId: string
  providerName: string
  model: ProviderModel
}

/** Shape of `GET /v1/providers/{name}`. */
export type ProviderResponse = {
  provider_id: string
  name: string
  base_url: string
  models: Array<{ name: string; enabled: boolean }>
  enabled: boolean
}

export type ProviderDetailStatus = 'idle' | 'loading' | 'loaded' | 'not-found' | 'error'

/** Shape returned by the provider list/create/update endpoints. */
export type ProviderListResponse = ProviderResponse[]
