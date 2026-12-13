import { httpApi } from './http.ts'

export type CredentialsUpdateResponse = {
  updated: string[]
}

export function updateCredentials(credentials: { webSearch?: Record<string, string> }) {
  const body: { web_search?: Record<string, string> } = {}
  if (credentials.webSearch) body.web_search = credentials.webSearch
  return httpApi.patch<CredentialsUpdateResponse>('/v1/credentials', body)
}
