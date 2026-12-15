import assert from 'node:assert/strict'
import { test } from 'node:test'
import { availableModels, createProviders, modelKey, validBaseUrl } from '../src/providers/catalog.ts'
import { providerReducer } from '../src/providers/reducer.ts'

function seededState() {
  const providers = createProviders().map((provider) => provider.id === 'openai'
    ? {
        ...provider,
        enabled: true,
        models: [
          { id: 'local-1', name: 'gpt-4o', enabled: true },
          { id: 'local-2', name: 'gpt-4o-mini', enabled: true },
        ],
      }
    : provider)
  return { providers, defaultModel: 'openai:gpt-4o', providerDetailStatus: {} }
}

const openaiDetail = {
  provider_id: 'uuid-openai',
  name: 'OpenAI',
  base_url: 'https://api.openai.com/v1',
  models: [{ name: 'gpt-4o', enabled: true }],
  enabled: true,
}

test('model keys use provider and model name, so they survive a reload', () => {
  assert.equal(modelKey('openai', 'gpt-4o'), 'openai:gpt-4o')
  assert.notEqual(modelKey('openai', 'gpt-4o'), modelKey('openai', 'local-1'))
})

test('availableModels only exposes enabled models of enabled providers', () => {
  const state = seededState()
  assert.deepEqual(availableModels(state.providers).map((choice) => choice.key), ['openai:gpt-4o', 'openai:gpt-4o-mini'])
  const disabled = state.providers.map((provider) => provider.id === 'openai' ? { ...provider, enabled: false } : provider)
  assert.deepEqual(availableModels(disabled), [])
})

test('choosing a default rejects keys that are not selectable', () => {
  const state = seededState()
  assert.equal(providerReducer(state, { type: 'default', key: 'openai:gpt-4o' }).defaultModel, 'openai:gpt-4o')
  assert.equal(providerReducer(state, { type: 'default', key: 'anthropic:claude' }).defaultModel, 'openai:gpt-4o')
})

test('disabling the model that is the default clears the default', () => {
  const state = seededState()
  const next = providerReducer(state, {
    type: 'update',
    id: 'openai',
    patch: { models: state.providers[0].models.map((model) => model.id === 'local-1' ? { ...model, enabled: false } : model) },
  })
  assert.equal(next.defaultModel, null)
})

test('provider detail merges models by name, adopts backend identity, and drops stale defaults', () => {
  const state = seededState()
  const next = providerReducer(state, { type: 'detail-loaded', id: 'openai', detail: { ...openaiDetail, models: [] }, dirty: false })
  const provider = next.providers.find((item) => item.id === 'openai')
  assert.equal(provider.providerId, 'uuid-openai')
  assert.deepEqual(provider.models, [])
  assert.equal(next.defaultModel, null, 'default points at a model the backend no longer has')
  assert.equal(next.providerDetailStatus.openai, 'loaded')
})

test('provider detail keeps local model ids when names match', () => {
  const state = seededState()
  const next = providerReducer(state, { type: 'detail-loaded', id: 'openai', detail: openaiDetail, dirty: false })
  const provider = next.providers.find((item) => item.id === 'openai')
  assert.deepEqual(provider.models, [{ id: 'local-1', name: 'gpt-4o', enabled: true }])
  assert.equal(next.defaultModel, 'openai:gpt-4o')
})

test('local edits made while a detail request is in flight win over the response', () => {
  const state = seededState()
  const edited = providerReducer(state, { type: 'update', id: 'openai', patch: { baseUrl: 'https://proxy.example.com/v1' } })
  const next = providerReducer(edited, { type: 'detail-loaded', id: 'openai', detail: openaiDetail, dirty: true })
  const provider = next.providers.find((item) => item.id === 'openai')
  assert.equal(provider.baseUrl, 'https://proxy.example.com/v1')
  assert.equal(provider.providerId, undefined)
  assert.equal(next.providerDetailStatus.openai, 'loaded')
})

test('auto-save preserves the typed URL when the server adds a trailing slash', () => {
  const state = providerReducer(seededState(), { type: 'update', id: 'openai', patch: { baseUrl: 'https://proxy.example.com' } })
  const submitted = state.providers[0]
  const action = { type: 'saved', submitted, detail: { ...openaiDetail, base_url: 'https://proxy.example.com/' } }

  const saved = providerReducer(state, action).providers[0]
  assert.equal(saved.baseUrl, 'https://proxy.example.com')
  assert.equal(saved.providerId, 'uuid-openai')

  const edited = providerReducer(state, { type: 'update', id: 'openai', patch: { baseUrl: 'https://proxy.example.com/v1' } })
  assert.equal(providerReducer(edited, action).providers[0].baseUrl, 'https://proxy.example.com/v1')
})

test('detail for an unknown provider only records status', () => {
  const state = seededState()
  const next = providerReducer(state, { type: 'detail-loaded', id: 'ghost', detail: openaiDetail, dirty: false })
  assert.deepEqual(next.providers, state.providers)
  assert.equal(next.providerDetailStatus.ghost, 'loaded')
})

test('base URLs must be http(s) without embedded credentials', () => {
  assert.equal(validBaseUrl('https://api.example.com/v1'), true)
  assert.equal(validBaseUrl('http://localhost:11434/v1'), true)
  assert.equal(validBaseUrl('ftp://example.com'), false)
  assert.equal(validBaseUrl('https://user:pass@example.com'), false)
  assert.equal(validBaseUrl('not a url'), false)
})

test('late initialization keeps edited fields and still hydrates provider identity and models', () => {
  const edited = providerReducer(seededState(), { type: 'update', id: 'openai', patch: { baseUrl: 'https://local.test', enabled: false } })
  const next = providerReducer(edited, { type: 'loaded', details: [openaiDetail], dirty: new Map([['openai', new Set(['baseUrl', 'enabled'])]]) })
  const provider = next.providers[0]
  assert.equal(provider.baseUrl, 'https://local.test')
  assert.equal(provider.enabled, false)
  assert.equal(provider.providerId, openaiDetail.provider_id)
  assert.equal(provider.models.length, 1)
})
