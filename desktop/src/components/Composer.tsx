import { useLayoutEffect, useRef, useSyncExternalStore, type RefObject } from 'react'
import { useTranslation } from 'react-i18next'
import type { ModelChoice } from '../providers/types'
import type { Session, SessionMode } from '../types'
import { Dropdown } from './Dropdown'
import type { Drafts } from '../hooks/drafts'
import { Icon } from './Icon'

const starters = [
  ['research', 'globe'], ['summarize', 'file'], ['plan', 'sessions'], ['code', 'code'],
] as const

export type ComposerState =
  | { phase: 'idle' | 'submitting' | 'interrupted' }
  | { phase: 'running' | 'cancelling'; onCancel?: () => void; locked: boolean }

function resize(input: HTMLTextAreaElement) {
  input.style.height = 'auto'
  input.style.height = `${Math.min(input.scrollHeight, 160)}px`
}

export type ComposerProps = {
  session: Session
  state: ComposerState
  drafts: Drafts
  hasMessages: boolean
  modelChoices: ModelChoice[]
  defaultModel: string | null
  visible: boolean
  onUpdate: (patch: Partial<Session>) => void
  onSubmit: () => void
  onSettings: () => void
  composerRef: RefObject<HTMLTextAreaElement | null>
}

export function Composer({ session, state, drafts, hasMessages, modelChoices, defaultModel, visible, onUpdate, onSubmit, onSettings, composerRef }: ComposerProps) {
  const { t } = useTranslation()
  const fileRef = useRef<HTMLInputElement>(null)
  const { remote } = session
  const draft = useSyncExternalStore(drafts.subscribe, () => drafts.read(session.id))
  const runActive = state.phase === 'running' || state.phase === 'cancelling'
  const onCancel = runActive ? state.onCancel : undefined
  const interrupted = state.phase === 'interrupted'
  const draftLocked = runActive ? state.locked : state.phase !== 'idle'
  const sendDisabled = draftLocked || runActive || !draft.trim()
  const spinning = !interrupted && (runActive || draftLocked)
  const actionLabel = runActive ? t('conversation.run.cancel') : t('composer.send')
  const currentDefault = modelChoices.find((choice) => choice.key === defaultModel)
  const savedModelLabel = remote && (currentDefault ? `${currentDefault.providerName} / ${remote.model}` : remote.model)

  useLayoutEffect(() => {
    const input = composerRef.current
    if (input && visible) resize(input)
  }, [draft, composerRef, visible])

  useLayoutEffect(() => {
    const input = composerRef.current
    if (!input || !visible) return
    let previousWidth = input.clientWidth
    const observer = new ResizeObserver(() => {
      if (input.clientWidth !== previousWidth) { previousWidth = input.clientWidth; resize(input) }
    })
    observer.observe(input)
    return () => observer.disconnect()
  }, [composerRef, visible])

  function addFiles(files: FileList | null) {
    if (!files || draftLocked) return
    // TODO(context): retain file handles and ingest contents through the agent runtime.
    // The layout currently stores names/sizes only; no file is read or uploaded.
    const additions = Array.from(files).filter((file) => !session.attachments.some((existing) => existing.name === file.name && existing.size === file.size))
    onUpdate({ attachments: [...session.attachments, ...additions.map((file) => ({ id: crypto.randomUUID(), name: file.name, size: file.size }))] })
  }

  function startDraft(prompt: string) {
    if (draftLocked || drafts.read(session.id)) return
    drafts.write(session.id, prompt)
    requestAnimationFrame(() => {
      composerRef.current?.focus()
      composerRef.current?.setSelectionRange(prompt.length, prompt.length)
    })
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
      {(remote || hasMessages) && <label htmlFor="session-input" className="sr-only">{t('composer.label')}</label>}
      <textarea id="session-input" ref={composerRef} readOnly={draftLocked} value={draft} rows={1} placeholder={t(hasMessages ? 'composer.followUp' : 'composer.placeholder')} onChange={(event) => drafts.write(session.id, event.target.value)} onKeyDown={(event) => {
        if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
          event.preventDefault()
          if (!event.repeat && !sendDisabled) event.currentTarget.form?.requestSubmit()
        }
      }} aria-describedby="composer-hint" />
      {session.attachments.length > 0 && <><div className="attachment-chips">{session.attachments.map((file) => <span className="attachment-chip" key={file.id}><Icon name="file" size={13} /><span title={file.name}>{file.name}</span><button type="button" className="chip-remove" aria-label={t('context.remove', { name: file.name })} onClick={() => onUpdate({ attachments: session.attachments.filter((item) => item.id !== file.id) })}><Icon name="close" size={11} /></button></span>)}</div><p className="attachment-hint">{t('context.pendingHint')}</p></>}
      <div className="composer-row">
        <div className="composer-options">
          {!hasMessages && !remote && <Dropdown<SessionMode> label={t('composer.mode')} value={session.mode} disabled={draftLocked}
            options={[
              { value: 'agent', label: t('modes.agent'), icon: 'spark' },
              { value: 'ask', label: t('modes.ask'), icon: 'chat' },
              { value: 'plan', label: t('modes.plan'), icon: 'sessions' },
            ]}
            onChange={mode => onUpdate({ mode })}
          />}
          {savedModelLabel ? <span className="composer-chip composer-chip-model" title={savedModelLabel}>
            <span className="composer-model-name">{savedModelLabel}</span>
          </span> : modelChoices.length ? <Dropdown label={t('composer.selectModel')} className="composer-chip-model"
            value={session.modelKey ?? ''} disabled={draftLocked}
            options={[
              { value: '', label: currentDefault ? `${t('providers.default')}: ${currentDefault.providerName} / ${currentDefault.model.name}` : t('composer.selectModel') },
              ...modelChoices.map(choice => ({
                value: choice.key,
                label: `${choice.providerName} / ${choice.model.name}${choice.key === defaultModel ? ` · ${t('providers.default')}` : ''}`,
              })),
            ]}
            onChange={modelKey => onUpdate({ modelKey: modelKey || undefined })}
          /> : <button type="button" className="composer-chip" onClick={onSettings}><Icon name="layers" size={15} /><span className="composer-model-name">{t('composer.selectModel')}</span><Icon name="down" size={13} /></button>}
          {modelChoices.length > 0 && <button type="button" className="icon-button composer-manage" aria-label={t('composer.manageModels')} title={t('composer.manageModels')} onClick={onSettings}><Icon name="settings" size={13} /></button>}
        </div>
        <div className="composer-actions"><button type="button" disabled={draftLocked} className="icon-button" title={t('context.addFiles')} aria-label={t('context.addFiles')} onClick={() => fileRef.current?.click()}><Icon name="attach" size={17} /></button>
          <button type={runActive ? 'button' : 'submit'}
            className={`composer-send${spinning ? ' is-running' : ''}`} disabled={runActive ? !onCancel : sendDisabled}
            aria-label={actionLabel} title={actionLabel} aria-busy={spinning}
            onClick={runActive ? onCancel : undefined}>
            {onCancel ? <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><rect width="12" height="12" x="2" y="2" rx="3" fill="currentColor" /></svg> : spinning ? (
              <svg className="composer-spinner" width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true">
                <circle cx="9" cy="9" r="7" stroke="currentColor" strokeWidth="2" opacity=".22" />
                <path d="M9 2a7 7 0 1 1-7 7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              </svg>
            ) : <Icon name="arrow" size={20} />}
          </button>
        </div>
      </div>
    </form>
    <p id="composer-hint" className={!remote && !hasMessages && draft ? 'composer-hint' : 'sr-only'}>{t('composer.hint')}</p>
    {!remote && !hasMessages && !draft && !draftLocked &&
      <div className="task-starters" role="group" aria-label={t('welcome.suggestions')}>
        {starters.map(([id, icon]) => <button key={id} type="button"
          onClick={() => startDraft(t(`welcome.${id}Prompt`))}>
          <Icon name={icon} size={16} />{t(`welcome.${id}`)}
        </button>)}
      </div>}
  </div>
}
