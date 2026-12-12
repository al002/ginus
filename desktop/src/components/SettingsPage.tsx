import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { modelKey, validBaseUrl } from '../providers/catalog'
import type { Provider, ProviderDetailStatus } from '../providers/types'
import type { TextSize, ThemePreference } from '../theme'
import { BrandMark, Icon } from './Icon'

type Section = 'general' | 'models'
type Props = {
  initialSection: Section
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
  const [section, setSection] = useState<Section>(props.initialSection)
  const [providerId, setProviderId] = useState<string | null>(null)
  const mainRef = useRef<HTMLElement>(null)
  const provider = props.providers.find((item) => item.id === providerId)

  useEffect(() => { mainRef.current?.focus() }, [])

  function navigate(next: Section, id: string | null = null) {
    setSection(next)
    setProviderId(id)
    if (next === 'models' && id) props.onProviderOpen(id)
    requestAnimationFrame(() => {
      mainRef.current?.focus()
      mainRef.current?.scrollTo(0, 0)
    })
  }

  return <div className="settings-layout">
    <a className="skip-link" href="#settings-main">{t('settings.skipToContent')}</a>
    <aside className="settings-sidebar" aria-label={t('settings.navigation')}>
      <header className="sidebar-brand"><BrandMark size={28} /><span>Ginus</span></header>
      <button type="button" className="settings-back" onClick={props.onBack}><Icon name="back" size={17} /><span>{t('settings.backToApp')}</span></button>
      <h2 className="section-label">{t('settings.title')}</h2>
      <nav aria-label={t('settings.navigation')}>
        <button type="button" className={`nav-item ${section === 'general' ? 'is-selected' : ''}`} aria-current={section === 'general' ? 'page' : undefined} onClick={() => navigate('general')}><Icon name="settings" /><span>{t('settings.general')}</span></button>
        <button type="button" className={`nav-item ${section === 'models' ? 'is-selected' : ''}`} aria-current={section === 'models' ? 'page' : undefined} onClick={() => navigate('models')}><Icon name="spark" /><span>{t('settings.models')}</span></button>
      </nav>
    </aside>
    <div className="settings-body">
      <main id="settings-main" className="settings-main" ref={mainRef} tabIndex={-1}>
        <div className="settings-page-content">
          {section === 'general' ? <>
            <div className="settings-page-heading"><span className="eyebrow">{t('settings.title')}</span><h1>{t('settings.general')}</h1></div>
            <section aria-label={t('settings.general')} className="settings-group"><div className="settings-card">
              <div className="setting-row"><fieldset className="settings-radio-fieldset"><legend>{t('settings.language')}</legend><div className="settings-radio-group"><label className="settings-radio"><input type="radio" name="language-preference" value="en" checked={i18n.resolvedLanguage === 'en'} onChange={() => {
                // TODO(preferences): sync language preference with backend configuration.
                void i18n.changeLanguage('en')
              }} /><span>English</span></label><label className="settings-radio"><input type="radio" name="language-preference" value="zh" checked={i18n.resolvedLanguage === 'zh'} onChange={() => {
                void i18n.changeLanguage('zh')
              }} /><span>简体中文</span></label></div></fieldset></div>
              <div className="setting-row"><fieldset className="settings-radio-fieldset"><legend>{t('settings.appearance')}</legend><div className="settings-radio-group"><label className="settings-radio"><input type="radio" name="theme-preference" value="system" checked={props.theme === 'system'} onChange={() => props.onThemeChange('system')} /><span>{t('settings.system')}</span></label><label className="settings-radio"><input type="radio" name="theme-preference" value="light" checked={props.theme === 'light'} onChange={() => props.onThemeChange('light')} /><span>{t('settings.light')}</span></label><label className="settings-radio"><input type="radio" name="theme-preference" value="dark" checked={props.theme === 'dark'} onChange={() => props.onThemeChange('dark')} /><span>{t('settings.dark')}</span></label></div></fieldset></div>
              <div className="setting-row"><fieldset className="settings-radio-fieldset"><legend>{t('settings.textSize')}</legend><div className="settings-radio-group"><label className="settings-radio"><input type="radio" name="text-size" value="small" checked={props.textSize === 'small'} onChange={() => props.onTextSizeChange('small')} /><span>{t('settings.small')}</span></label><label className="settings-radio"><input type="radio" name="text-size" value="standard" checked={props.textSize === 'standard'} onChange={() => props.onTextSizeChange('standard')} /><span>{t('settings.standard')}</span></label><label className="settings-radio"><input type="radio" name="text-size" value="large" checked={props.textSize === 'large'} onChange={() => props.onTextSizeChange('large')} /><span>{t('settings.large')}</span></label></div></fieldset></div>
            </div></section>
            <section className="settings-group settings-preview" aria-labelledby="settings-preview-heading"><div className="settings-section-heading"><h2 id="settings-preview-heading">{t('settings.preview')}</h2></div><div className="settings-card preview-card"><span className="preview-kicker">Ginus</span><h2>{t('settings.previewTitle')}</h2><p>{t('settings.previewBody')}</p><div className="preview-lines" aria-hidden="true"><span /><span /><span /></div></div></section>
          </> : provider ? <ProviderEditor key={provider.id} provider={provider} detailStatus={props.providerDetailStatus[provider.id] ?? 'idle'} defaultModel={props.defaultModel} onChange={(patch) => props.onProviderChange(provider.id, patch)} onDefaultChange={props.onDefaultChange} onBack={() => navigate('models')} /> : <>
            <div className="settings-page-heading"><span className="eyebrow">{t('settings.title')}</span><h1>{t('settings.models')}</h1><p>{t('providers.description')}</p></div>
            <section className="settings-group" aria-labelledby="providers-heading"><div className="settings-section-heading"><h2 id="providers-heading">{t('settings.models')}</h2><p>{t('providers.configureHint')}</p></div><ul className="provider-list">{props.providers.map((item) => <li key={item.id}><button type="button" className="provider-list-button" onClick={() => navigate('models', item.id)}><span className="provider-icon" aria-hidden="true">{item.name.slice(0, 1)}</span><span className="provider-list-copy"><span className="provider-name">{item.name}</span><span className="provider-meta">{t('providers.modelCount', { count: item.models.length })}</span></span><span className={`provider-status ${item.enabled ? 'is-enabled' : ''}`}>{item.enabled ? <><Icon name="check" size={13} />{t('providers.enabled')}</> : t('providers.disabled')}</span><Icon name="chevron" size={17} className="provider-chevron" /></button></li>)}</ul></section>
          </>}
        </div>
      </main>
    </div>
  </div>
}

function ProviderEditor({ provider, detailStatus, defaultModel, onChange, onDefaultChange, onBack }: {
  provider: Provider
  detailStatus: ProviderDetailStatus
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
    <button type="button" className="text-button provider-back" onClick={onBack}><Icon name="back" size={15} />{t('providers.allProviders')}</button>
    <div className="settings-page-heading provider-heading"><span className="eyebrow">{t('settings.models')}</span><h1>{provider.name}</h1><p>{t('providers.configureHint')}</p></div>
    {detailStatus === 'loading' && <p className="field-hint" role="status">{t('providers.detailLoading')}</p>}
    {detailStatus === 'not-found' && <p className="field-hint">{t('providers.detailNotSaved')}</p>}
    {detailStatus === 'error' && <p className="field-hint" role="alert">{t('providers.detailError')}</p>}
    <section className="settings-group" aria-labelledby="provider-connection-heading"><div className="settings-section-heading"><h2 id="provider-connection-heading">{t('providers.connection')}</h2><p>{t('providers.baseUrlHint')}</p></div><div className="settings-card">
      <div className="setting-row"><div className="setting-copy"><label htmlFor="provider-enabled">{t('providers.enableProvider')}</label><span>{t('providers.enableHint')}</span></div><input id="provider-enabled" className="switch-input" role="switch" type="checkbox" checked={provider.enabled} onChange={(event) => onChange({ enabled: event.target.checked })} /></div>
      <div className="provider-field"><label htmlFor="provider-base-url">Base URL</label><input id="provider-base-url" type="url" value={provider.baseUrl} placeholder="https://api.example.com/v1" spellCheck={false} autoCapitalize="none" aria-invalid={invalidUrl || undefined} aria-describedby={invalidUrl ? 'base-url-error' : undefined} onChange={(event) => onChange({ baseUrl: event.target.value })} onBlur={() => setUrlTouched(true)} />{invalidUrl && <p id="base-url-error" className="field-error">{t('providers.invalidUrl')}</p>}</div>
      <div className="provider-field"><label htmlFor="provider-api-key">API Key{!provider.requiresKey && <span className="optional-label">{t('providers.optional')}</span>}</label><div className="secret-input"><input id="provider-api-key" type={showKey ? 'text' : 'password'} value={provider.apiKey} placeholder={t('providers.keyPlaceholder')} autoComplete="off" autoCapitalize="none" spellCheck={false} onChange={(event) => onChange({ apiKey: event.target.value })} /><button type="button" className="icon-button" aria-label={t(showKey ? 'providers.hideKey' : 'providers.showKey')} aria-pressed={showKey} onClick={() => setShowKey((value) => !value)}><Icon name={showKey ? 'eyeOff' : 'eye'} size={17} /></button></div><p className="field-hint">{t('providers.keyHint')}</p></div>
    </div></section>
    <section className="settings-group" aria-labelledby="models-heading"><div className="settings-section-heading"><h2 id="models-heading">{t('providers.modelNames')}</h2><p>{t('providers.modelsHint')}</p></div><div className="settings-card models-card">
      {provider.models.length ? <ul className="configured-models">{provider.models.map((model, index) => {
        const key = modelKey(provider.id, model.name)
        const isDefault = key === defaultModel
        return <li key={model.id}><div className="configured-model-name"><span title={model.name}>{model.name}</span></div><div className="configured-model-actions"><label className="default-model-option" title={t('providers.setDefault', { name: model.name })}><input type="radio" name="default-model" checked={isDefault} disabled={!provider.enabled || !model.enabled} onChange={() => onDefaultChange(key)} /><span>{t('providers.default')}</span><span className="sr-only"> · {model.name}</span></label><input className="switch-input" role="switch" type="checkbox" aria-label={t('providers.enableModel', { name: model.name })} checked={model.enabled} onChange={(event) => onChange({ models: provider.models.map((item) => item.id === model.id ? { ...item, enabled: event.target.checked } : item) })} /><button type="button" className="icon-button" aria-label={t('providers.removeModel', { name: model.name })} onClick={() => { setRemoved({ model, index }); onChange({ models: provider.models.filter((item) => item.id !== model.id) }); requestAnimationFrame(() => addModelRef.current?.focus()) }}><Icon name="close" size={15} /></button></div></li>
      })}</ul> : <div className="models-empty"><Icon name="spark" size={20} /><p>{t('providers.noModels')}</p></div>}
      {provider.models.length > 0 && !provider.enabled && <p className="field-hint">{t('providers.enableForDefault')}</p>}
      {removed && <div className="undo-message" role="status"><span>{t('providers.removed', { name: removed.model.name })}</span><button type="button" className="text-button" disabled={provider.models.some((item) => item.name.toLocaleLowerCase() === removed.model.name.toLocaleLowerCase())} onClick={() => { const models = [...provider.models]; models.splice(removed.index, 0, removed.model); onChange({ models }); setRemoved(null) }}>{t('providers.undo')}</button></div>}
      <form className="add-model-form" noValidate onSubmit={(event) => { event.preventDefault(); addModel() }}><label htmlFor="new-model-name">{t('providers.addModel')}</label><div><input id="new-model-name" ref={addModelRef} value={newModel} maxLength={200} autoComplete="off" spellCheck={false} placeholder={t('providers.modelPlaceholder')} aria-invalid={!!modelError || undefined} aria-describedby={modelError ? 'model-name-error' : undefined} onChange={(event) => { setNewModel(event.target.value); setModelError('') }} /><button type="submit" className="button-secondary"><Icon name="plus" size={15} />{t('providers.add')}</button></div>{modelError && <p id="model-name-error" className="field-error" role="alert">{t(modelError)}</p>}</form>
    </div></section>
  </>
}
