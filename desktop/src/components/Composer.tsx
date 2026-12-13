import { useLayoutEffect, useRef, type RefObject } from 'react'
import { useTranslation } from 'react-i18next'
import type { ModelChoice } from '../providers/types'
import type { Session, SessionMode } from '../types'
import { Icon } from './Icon'

export type ComposerProps = {
  session: Session
  busy: boolean
  runActive: boolean
  hasMessages: boolean
  modelChoices: ModelChoice[]
  defaultModel: string | null
  visible: boolean
  onUpdate: (patch: Partial<Session>) => void
  onSubmit: () => void
  onSettings: () => void
  composerRef: RefObject<HTMLTextAreaElement | null>
}

export function Composer({ session, busy, runActive, hasMessages, modelChoices, defaultModel, visible, onUpdate, onSubmit, onSettings, composerRef }: ComposerProps) {
  const { t } = useTranslation()
  const fileRef = useRef<HTMLInputElement>(null)
  const { remote } = session
  const draftLocked = busy || session.executionState === 'creating'
  const sendDisabled = draftLocked || runActive || !session.draft.trim()
  const currentDefault = modelChoices.find((choice) => choice.key === defaultModel)
  const savedModelLabel = remote && (currentDefault ? `${currentDefault.providerName} / ${remote.model}` : remote.model)

  useLayoutEffect(() => {
    const input = composerRef.current
    if (!input || !visible) return
    // Grow only as content needs it; keep an empty composer to one line.
    const resize = () => {
      input.style.height = 'auto'
      input.style.height = `${Math.min(input.scrollHeight, 160)}px`
    }
    resize()
    // Reflow on window/sidebar resize; visibility changes also remeasure text size.
    let previousWidth = input.clientWidth
    const observer = new ResizeObserver(() => {
      if (input.clientWidth !== previousWidth) { previousWidth = input.clientWidth; resize() }
    })
    observer.observe(input)
    return () => observer.disconnect()
  }, [session.draft, composerRef, visible])

  function addFiles(files: FileList | null) {
    if (!files || draftLocked) return
    // TODO(context): retain file handles and ingest contents through the agent runtime.
    // The layout currently stores names/sizes only; no file is read or uploaded.
    const additions = Array.from(files).filter((file) => !session.attachments.some((existing) => existing.name === file.name && existing.size === file.size))
    onUpdate({ attachments: [...session.attachments, ...additions.map((file) => ({ id: crypto.randomUUID(), name: file.name, size: file.size }))] })
  }

  return <div className="composer-area">
    <input ref={fileRef} type="file" multiple hidden onChange={(event) => {
      addFiles(event.target.files)
      event.target.value = ''
    }} />
    <form className="composer" onSubmit={(event) => {
      event.preventDefault()
      if (!sendDisabled) onSubmit()
    }}>
      <label htmlFor="session-input" className="sr-only">{t('composer.label')}</label>
      <textarea id="session-input" ref={composerRef} readOnly={draftLocked} value={session.draft} rows={1} placeholder={t(hasMessages ? 'composer.followUp' : 'composer.placeholder')} onChange={(event) => onUpdate({ draft: event.target.value })} onKeyDown={(event) => {
        if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
          event.preventDefault()
          if (!event.repeat && !sendDisabled) event.currentTarget.form?.requestSubmit()
        }
      }} aria-describedby="composer-hint" />
      {session.attachments.length > 0 && <><div className="attachment-chips">{session.attachments.map((file) => <span className="attachment-chip" key={file.id}><Icon name="file" size={13} /><span title={file.name}>{file.name}</span><button type="button" className="chip-remove" aria-label={t('context.remove', { name: file.name })} onClick={() => onUpdate({ attachments: session.attachments.filter((item) => item.id !== file.id) })}><Icon name="close" size={11} /></button></span>)}</div><p className="attachment-hint">{t('context.pendingHint')}</p></>}
      <div className="composer-row">
        <div className="composer-options">
          <label className="composer-chip">
            <Icon name={session.mode === 'agent' ? 'spark' : session.mode === 'plan' ? 'sessions' : 'chat'} size={13} />
            <span className="sr-only">{t('composer.mode')}</span>
            <select disabled={draftLocked || Boolean(remote)} value={session.mode} onChange={(event) => onUpdate({ mode: event.target.value as SessionMode })}>
              <option value="agent">{t('modes.agent')}</option>
              <option value="ask">{t('modes.ask')}</option>
              <option value="plan">{t('modes.plan')}</option>
            </select>
          </label>
          {savedModelLabel ? <span className="composer-chip composer-chip-model" title={savedModelLabel}>
            <span className="composer-model-name">{savedModelLabel}</span>
          </span> : modelChoices.length ? <label className="composer-chip composer-chip-model">
            <span className="sr-only">{t('composer.selectModel')}</span>
            <select disabled={draftLocked} value={session.modelKey ?? ''} onChange={(event) => onUpdate({ modelKey: event.target.value || undefined })}>
              <option value="">{currentDefault ? `${t('providers.default')}: ${currentDefault.providerName} / ${currentDefault.model.name}` : t('composer.selectModel')}</option>
              {modelChoices.map((choice) => <option key={choice.key} value={choice.key}>
                {choice.providerName} / {choice.model.name}{choice.key === defaultModel ? ` · ${t('providers.default')}` : ''}
              </option>)}
            </select>
          </label> : <button type="button" className="composer-chip" onClick={onSettings}>{t('composer.selectModel')}<Icon name="down" size={11} /></button>}
          {modelChoices.length > 0 && <button type="button" className="icon-button composer-manage" aria-label={t('composer.manageModels')} title={t('composer.manageModels')} onClick={onSettings}><Icon name="settings" size={13} /></button>}
        </div>
        <div className="composer-actions"><button type="button" disabled={draftLocked} className="icon-button" title={t('context.addFiles')} aria-label={t('context.addFiles')} onClick={() => fileRef.current?.click()}><Icon name="attach" size={17} /></button><button type="submit" className="composer-send" disabled={sendDisabled} aria-label={t('composer.send')} title={t('composer.send')}><Icon name="arrow" size={16} /></button></div>
      </div>
    </form>
    <p id="composer-hint" className="sr-only">{t('composer.hint')}</p>
  </div>
}
