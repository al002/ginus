import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { modelKey, validBaseUrl } from '../providers/catalog'
import { updateCredentials } from '../api/credentials'
import type { Provider, ProviderDetailStatus } from '../providers/types'
import type { TextSize, ThemePreference } from '../theme'
import { BrandMark, Icon } from './Icon'
import { SettingsButton, SettingsInput, SettingsSecretInput } from './SettingsControls'

export type SettingsSection = 'general' | 'api-keys' | 'models'
type Props = {
  initialSection: SettingsSection
  theme: ThemePreference
  onThemeChange: (theme: ThemePreference) => void
  textSize: TextSize
  onTextSizeChange: (size: TextSize) => void
  providers: Provider[]
  providerDetailStatus: Record<string, ProviderDetailStatus>
  defaultModel: string | null
  onProviderOpen: (id: string) => void
  onProviderChange: (id: string, patch: Partial<Provider>) => void
  onDefaultChange: (key: string) => void
  onBack: () => void
}

export function SettingsPage(props: Props) {
  const { t, i18n } = useTranslation()
  const [section, setSection] = useState<SettingsSection>(props.initialSection)
  const [tavilyKey, setTavilyKey] = useState('')
  const [showTavilyKey, setShowTavilyKey] = useState(false)
  const [tavilySaved, setTavilySaved] = useState(false)
  const [tavilySaving, setTavilySaving] = useState(false)
  const [tavilySaveError, setTavilySaveError] = useState(false)
  const [providerId, setProviderId] = useState<string | null>(null)
  const mainRef = useRef<HTMLElement>(null)
  const provider = props.providers.find((item) => item.id === providerId)

  useEffect(() => { mainRef.current?.focus() }, [])

  function navigate(next: SettingsSection, id: string | null = null) {
    setSection(next)
    setProviderId(id)
    if (next === 'models' && id) props.onProviderOpen(id)
    requestAnimationFrame(() => {
      mainRef.current?.focus()
      mainRef.current?.scrollTo(0, 0)
    })
  }

  return <div className="settings-shell">
    <a className="skip-link" href="#settings-main">{t('settings.skipToContent')}</a>
    <aside className="settings-rail" aria-label={t('settings.navigation')}>
      <header className="rail-brand"><BrandMark size={24} /><strong>Ginus</strong></header>
      <button type="button" className="settings-back" title={t('settings.backToApp')} onClick={props.onBack}><Icon name="back" size={15} /><span>{t('settings.backToApp')}</span></button>
      <h2 className="rail-label">{t('settings.title')}</h2>
      <nav className="rail-nav" aria-label={t('settings.navigation')}>
        <button type="button" className={`rail-row ${section === 'general' ? 'is-current' : ''}`} title={t('settings.general')} aria-current={section === 'general' ? 'page' : undefined} onClick={() => navigate('general')}><Icon name="settings" size={15} /><span>{t('settings.general')}</span></button>
        <button type="button" className={`rail-row ${section === 'api-keys' ? 'is-current' : ''}`} title={t('settings.apiKeys')} aria-current={section === 'api-keys' ? 'page' : undefined} onClick={() => navigate('api-keys')}><Icon name="key" size={15} /><span>{t('settings.apiKeys')}</span></button>
        <button type="button" className={`rail-row ${section === 'models' ? 'is-current' : ''}`} title={t('settings.models')} aria-current={section === 'models' ? 'page' : undefined} onClick={() => navigate('models')}><Icon name="spark" size={15} /><span>{t('settings.models')}</span></button>
      </nav>
    </aside>
    <div className="settings-body">
      <main id="settings-main" className="settings-main" ref={mainRef} tabIndex={-1}>
        <div className="settings-content">
          {section === 'general' ? <>
            <header className="settings-head"><h1>{t('settings.general')}</h1><p>{t('settings.generalHint')}</p></header>
            <section className="settings-block" aria-label={t('settings.general')}>
              <fieldset className="setting-field">
                <legend className="sr-only">{t('settings.language')}</legend>
                <div className="setting-copy"><span className="setting-label">{t('settings.language')}</span><p className="setting-hint">{t('settings.languageHint')}</p></div>
                <div className="setting-options"><label className="radio-option"><input type="radio" name="language-preference" value="en" checked={i18n.resolvedLanguage === 'en'} onChange={() => {
                  // TODO(preferences): sync language preference with backend configuration.
                  void i18n.changeLanguage('en')
                }} /><span>English</span></label><label className="radio-option"><input type="radio" name="language-preference" value="zh" checked={i18n.resolvedLanguage === 'zh'} onChange={() => {
                  void i18n.changeLanguage('zh')
                }} /><span>简体中文</span></label></div>
              </fieldset>
              <fieldset className="setting-field">
                <legend className="sr-only">{t('settings.appearance')}</legend>
                <div className="setting-copy"><span className="setting-label">{t('settings.appearance')}</span><p className="setting-hint">{t('settings.appearanceHint')}</p></div>
                <div className="setting-options"><label className="radio-option"><input type="radio" name="theme-preference" value="system" checked={props.theme === 'system'} onChange={() => props.onThemeChange('system')} /><span>{t('settings.system')}</span></label><label className="radio-option"><input type="radio" name="theme-preference" value="light" checked={props.theme === 'light'} onChange={() => props.onThemeChange('light')} /><span>{t('settings.light')}</span></label><label className="radio-option"><input type="radio" name="theme-preference" value="dark" checked={props.theme === 'dark'} onChange={() => props.onThemeChange('dark')} /><span>{t('settings.dark')}</span></label></div>
              </fieldset>
              <fieldset className="setting-field">
                <legend className="sr-only">{t('settings.textSize')}</legend>
                <div className="setting-copy"><span className="setting-label">{t('settings.textSize')}</span><p className="setting-hint">{t('settings.textSizeHint')}</p></div>
                <div className="setting-options"><label className="radio-option"><input type="radio" name="text-size" value="small" checked={props.textSize === 'small'} onChange={() => props.onTextSizeChange('small')} /><span>{t('settings.small')}</span></label><label className="radio-option"><input type="radio" name="text-size" value="standard" checked={props.textSize === 'standard'} onChange={() => props.onTextSizeChange('standard')} /><span>{t('settings.standard')}</span></label><label className="radio-option"><input type="radio" name="text-size" value="large" checked={props.textSize === 'large'} onChange={() => props.onTextSizeChange('large')} /><span>{t('settings.large')}</span></label></div>
              </fieldset>
            </section>
            <section className="settings-block" aria-labelledby="settings-preview-heading">
              <div className="settings-block-head"><h2 id="settings-preview-heading">{t('settings.preview')}</h2></div>
              <div className="preview-sample"><strong>{t('settings.previewTitle')}</strong><p>{t('settings.previewBody')}</p></div>
            </section>
          </> : section === 'api-keys' ? <>
            <header className="settings-head"><h1>{t('settings.apiKeys')}</h1><p>{t('settings.apiKeysHint')}</p></header>
            <section className="settings-block api-keys-block" aria-labelledby="api-keys-heading">
              <div className="settings-block-head"><h2 id="api-keys-heading">{t('settings.tavily')}</h2><p>{t('settings.tavilyHint')}</p></div>
              <form className="api-key-form" onSubmit={async (event) => {
                event.preventDefault()
                if (tavilySaving) return
                setTavilySaveError(false)
                setTavilySaved(false)
                setTavilySaving(true)
                try {
                  await updateCredentials({ webSearch: { tavily: tavilyKey } })
                  setTavilySaved(true)
                } catch {
                  setTavilySaveError(true)
                } finally {
                  setTavilySaving(false)
                }
              }}>
                <label htmlFor="tavily-api-key">{t('settings.apiKey')}</label>
                <SettingsSecretInput id="tavily-api-key" value={tavilyKey} placeholder={t('settings.apiKeyPlaceholder')} autoComplete="off" autoCapitalize="none" spellCheck={false} aria-describedby={tavilySaveError ? 'tavily-api-key-error' : 'tavily-api-key-hint'} visible={showTavilyKey} toggleLabel={t(showTavilyKey ? 'providers.hideKey' : 'providers.showKey')} onToggleVisibility={() => setShowTavilyKey((value) => !value)} onChange={(event) => { setTavilyKey(event.target.value); setTavilySaved(false); setTavilySaveError(false) }} />
                {tavilySaveError ? <p id="tavily-api-key-error" className="field-error" role="alert">{t('settings.saveError')}</p> : <p id="tavily-api-key-hint" className="field-hint">{t('settings.apiKeyHint')}</p>}
                <div className="api-key-actions"><SettingsButton type="submit" disabled={tavilySaving}>{tavilySaving ? t('settings.saving') : t('settings.saveKey')}</SettingsButton>{tavilySaved && <span className="api-key-saved" role="status"><Icon name="check" size={14} />{t('settings.saved')}</span>}</div>
              </form>
            </section>
          </> : provider ? <ProviderEditor key={provider.id} provider={provider} defaultModel={props.defaultModel} onChange={(patch) => props.onProviderChange(provider.id, patch)} onDefaultChange={props.onDefaultChange} onBack={() => navigate('models')} /> : <>
            <header className="settings-head"><h1>{t('settings.models')}</h1><p>{t('providers.description')}</p></header>
            <section className="settings-block" aria-labelledby="providers-heading">
              <div className="settings-block-head"><h2 id="providers-heading">{t('settings.models')}</h2><p>{t('providers.configureHint')}</p></div>
              <ul className="provider-rows">{props.providers.map((item) => <li key={item.id}><button type="button" className="provider-row" onClick={() => navigate('models', item.id)}><span className="provider-mark" aria-hidden="true">{item.name.slice(0, 1)}</span><span className="provider-copy"><span className="provider-name">{item.name}</span><span className="provider-meta">{t('providers.modelCount', { count: item.models.length })}</span></span><span className={`provider-state ${item.enabled ? 'is-on' : ''}`}>{item.enabled ? <><span className="state-dot" aria-hidden="true" />{t('providers.enabled')}</> : t('providers.disabled')}</span><Icon name="chevron" size={15} /></button></li>)}</ul>
            </section>
          </>}
        </div>
      </main>
    </div>
  </div>
}

function ProviderEditor({ provider, defaultModel, onChange, onDefaultChange, onBack }: {
  provider: Provider
  defaultModel: string | null
  onChange: (patch: Partial<Provider>) => void
  onDefaultChange: (key: string) => void
  onBack: () => void
}) {
  const { t } = useTranslation()
  const [showKey, setShowKey] = useState(false)
  const [urlTouched, setUrlTouched] = useState(false)
  const [newModel, setNewModel] = useState('')
  const [modelError, setModelError] = useState('')
  const [removed, setRemoved] = useState<{ model: Provider['models'][number]; index: number } | null>(null)
  const addModelRef = useRef<HTMLInputElement>(null)
  const invalidUrl = urlTouched && !validBaseUrl(provider.baseUrl)

  function addModel() {
    const name = newModel.trim()
    const error = !name ? 'providers.nameRequired' : provider.models.some((model) => model.name.toLocaleLowerCase() === name.toLocaleLowerCase()) ? 'providers.duplicateModel' : ''
    if (error) { setModelError(error); addModelRef.current?.focus(); return }
    onChange({ models: [...provider.models, { id: crypto.randomUUID(), name, enabled: true }] })
    setNewModel('')
    setModelError('')
    addModelRef.current?.focus()
  }

  return <>
    <button type="button" className="text-button settings-back-link" onClick={onBack}><Icon name="back" size={14} />{t('providers.allProviders')}</button>
    <header className="settings-head"><h1>{provider.name}</h1><p>{t('providers.configureHint')}</p></header>
    <section className="settings-block" aria-labelledby="provider-connection-heading">
      <div className="settings-block-head"><h2 id="provider-connection-heading">{t('providers.connection')}</h2><p>{t('providers.baseUrlHint')}</p></div>
      <div className="setting-field setting-field-inline"><div className="setting-copy"><label htmlFor="provider-enabled">{t('providers.enableProvider')}</label><p className="setting-hint">{t('providers.enableHint')}</p></div><input id="provider-enabled" className="switch-input" role="switch" type="checkbox" checked={provider.enabled} onChange={(event) => onChange({ enabled: event.target.checked })} /></div>
      <div className="field"><label htmlFor="provider-base-url">{t('providers.baseUrl')}</label><SettingsInput id="provider-base-url" type="url" value={provider.baseUrl} placeholder="https://api.example.com/v1" spellCheck={false} autoCapitalize="none" aria-invalid={invalidUrl || undefined} aria-describedby={invalidUrl ? 'base-url-error' : undefined} onChange={(event) => onChange({ baseUrl: event.target.value })} onBlur={() => setUrlTouched(true)} />{invalidUrl && <p id="base-url-error" className="field-error">{t('providers.invalidUrl')}</p>}</div>
      <div className="field"><label htmlFor="provider-api-key">API Key{!provider.requiresKey && <span className="optional-label">{t('providers.optional')}</span>}</label><SettingsSecretInput id="provider-api-key" value={provider.apiKey} placeholder={t('providers.keyPlaceholder')} autoComplete="off" autoCapitalize="none" spellCheck={false} visible={showKey} toggleLabel={t(showKey ? 'providers.hideKey' : 'providers.showKey')} onToggleVisibility={() => setShowKey((value) => !value)} onChange={(event) => onChange({ apiKey: event.target.value })} /><p className="field-hint">{t('providers.keyHint')}</p></div>
    </section>
    <section className="settings-block" aria-labelledby="models-heading">
      <div className="settings-block-head"><h2 id="models-heading">{t('providers.modelNames')}</h2><p>{t('providers.modelsHint')}</p></div>
      {provider.models.length ? <ul className="model-rows">{provider.models.map((model, index) => {
        const key = modelKey(provider.id, model.name)
        const isDefault = key === defaultModel
        return <li key={model.id}><span className="model-name" title={model.name}>{model.name}</span><div className="model-actions"><label className="default-option" title={t('providers.setDefault', { name: model.name })}><input type="radio" name="default-model" checked={isDefault} disabled={!provider.enabled || !model.enabled} onChange={() => onDefaultChange(key)} /><span>{t('providers.default')}</span><span className="sr-only"> · {model.name}</span></label><input className="switch-input" role="switch" type="checkbox" aria-label={t('providers.enableModel', { name: model.name })} checked={model.enabled} onChange={(event) => onChange({ models: provider.models.map((item) => item.id === model.id ? { ...item, enabled: event.target.checked } : item) })} /><button type="button" className="icon-button" aria-label={t('providers.removeModel', { name: model.name })} onClick={() => { setRemoved({ model, index }); onChange({ models: provider.models.filter((item) => item.id !== model.id) }); requestAnimationFrame(() => addModelRef.current?.focus()) }}><Icon name="close" size={14} /></button></div></li>
      })}</ul> : <div className="models-empty"><p>{t('providers.noModels')}</p></div>}
      {provider.models.length > 0 && !provider.enabled && <p className="field-hint">{t('providers.enableForDefault')}</p>}
      {removed && <div className="undo-message" role="status"><span>{t('providers.removed', { name: removed.model.name })}</span><button type="button" className="text-button" disabled={provider.models.some((item) => item.name.toLocaleLowerCase() === removed.model.name.toLocaleLowerCase())} onClick={() => { const models = [...provider.models]; models.splice(removed.index, 0, removed.model); onChange({ models }); setRemoved(null) }}>{t('providers.undo')}</button></div>}
      <form className="add-model-form" noValidate onSubmit={(event) => { event.preventDefault(); addModel() }}><label htmlFor="new-model-name">{t('providers.addModel')}</label><div><SettingsInput id="new-model-name" ref={addModelRef} value={newModel} maxLength={200} autoComplete="off" spellCheck={false} placeholder={t('providers.modelPlaceholder')} aria-invalid={!!modelError || undefined} aria-describedby={modelError ? 'model-name-error' : undefined} onChange={(event) => { setNewModel(event.target.value); setModelError('') }} /><SettingsButton type="submit"><Icon name="plus" size={14} />{t('providers.add')}</SettingsButton></div>{modelError && <p id="model-name-error" className="field-error" role="alert">{t(modelError)}</p>}</form>
    </section>
  </>
}
