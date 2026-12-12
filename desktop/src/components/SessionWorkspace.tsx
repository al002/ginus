import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react'
import type { ModelChoice } from '../providers/types'
import { useTranslation } from 'react-i18next'
import type { Session, SessionMode } from '../types'
import { Icon } from './Icon'

export function SessionWorkspace({ session, modelChoices, defaultModel, visible, onUpdate, onSubmit, onSettings, composerRef }: {
  session: Session
  modelChoices: ModelChoice[]
  defaultModel: string | null
  visible: boolean
  onUpdate: (patch: Partial<Session>) => void
  onSubmit: () => void
  onSettings: () => void
  composerRef: RefObject<HTMLTextAreaElement | null>
}) {
  const { t } = useTranslation()
  const fileRef = useRef<HTMLInputElement>(null)
  const messagesEnd = useRef<HTMLDivElement>(null)
  const hasMessages = session.messages.length > 0
  const selectedModel = modelChoices.some((choice) => choice.key === session.modelKey) ? session.modelKey : ''
  const currentDefault = modelChoices.find((choice) => choice.key === defaultModel)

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

  useEffect(() => {
    if (session.messages.length) messagesEnd.current?.scrollIntoView({ block: 'end' })
  }, [session.messages.length])

  function addFiles(files: FileList | null) {
    if (!files) return
    // TODO(context): retain file handles and ingest contents through the agent runtime.
    // The layout currently stores names/sizes only; no file is read or uploaded.
    const additions = Array.from(files).filter((file) => !session.attachments.some((existing) => existing.name === file.name && existing.size === file.size))
    onUpdate({ attachments: [...session.attachments, ...additions.map((file) => ({ id: crypto.randomUUID(), name: file.name, size: file.size }))] })
  }

  const composer = <div className="composer-area">
    <form className="session-composer" onSubmit={(event) => { event.preventDefault(); onSubmit() }}>
      <label htmlFor="session-input" className="sr-only">{t('composer.label')}</label>
      <textarea id="session-input" ref={composerRef} value={session.draft} rows={1} placeholder={t(hasMessages ? 'composer.followUp' : 'composer.placeholder')} onChange={(event) => onUpdate({ draft: event.target.value })} onKeyDown={(event) => {
        if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && !event.repeat) { event.preventDefault(); onSubmit() }
      }} aria-describedby="composer-hint" />
      {session.attachments.length > 0 && <div className="attachment-chips">{session.attachments.map((file) => <span className="attachment-chip" key={file.id}><Icon name="file" size={14} /><span title={file.name}>{file.name}</span><button type="button" className="chip-remove" aria-label={t('context.remove', { name: file.name })} onClick={() => onUpdate({ attachments: session.attachments.filter((item) => item.id !== file.id) })}><Icon name="close" size={12} /></button></span>)}</div>}
      <div className="composer-toolbar">
        <div className="composer-options">
          <label className="mode-select"><Icon name={session.mode === 'agent' ? 'spark' : session.mode === 'plan' ? 'sessions' : 'chat'} size={15} /><span className="sr-only">{t('composer.mode')}</span><select aria-label={t('composer.mode')} value={session.mode} onChange={(event) => onUpdate({ mode: event.target.value as SessionMode })}><option value="agent">{t('modes.agent')}</option><option value="ask">{t('modes.ask')}</option><option value="plan">{t('modes.plan')}</option></select></label>
          {modelChoices.length ? <label className="composer-model-select"><span className="sr-only">{t('composer.selectModel')}</span><select value={selectedModel} onChange={(event) => onUpdate({ modelKey: event.target.value || undefined })}><option value="">{currentDefault ? `${t('providers.default')}: ${currentDefault.providerName} / ${currentDefault.model.name}` : t('composer.selectModel')}</option>{modelChoices.map((choice) => <option key={choice.key} value={choice.key}>{choice.providerName} / {choice.model.name}{choice.key === defaultModel ? ` · ${t('providers.default')}` : ''}</option>)}</select></label> : <button type="button" className="model-button" onClick={onSettings}>{t('composer.selectModel')}<Icon name="down" size={12} /></button>}
          {modelChoices.length > 0 && <button type="button" className="icon-button manage-models" aria-label={t('composer.manageModels')} title={t('composer.manageModels')} onClick={onSettings}><Icon name="settings" size={14} /></button>}
        </div>
        <div className="composer-actions"><button type="button" className="icon-button" title={t('context.addFiles')} aria-label={t('context.addFiles')} onClick={() => fileRef.current?.click()}><Icon name="attach" size={18} /></button><button type="submit" className="send-button" disabled={!session.draft.trim()} aria-label={t('composer.send')} title={t('composer.send')}><Icon name="arrow" size={18} /></button></div>
      </div>
    </form>
    <p id="composer-hint" className="sr-only">{t('composer.hint')}</p>
  </div>

  return <div className="session-workspace">
    <input ref={fileRef} type="file" multiple hidden onChange={(event) => { addFiles(event.target.files); event.target.value = '' }} />
    <section className={`conversation ${hasMessages ? 'has-messages' : ''}`} aria-label={t('layout.conversation')}>
      {hasMessages ? <>
        <div className="message-scroll"><div className="message-thread">
          {session.messages.map((message) => <article className="user-message" key={message.id}><span className="message-avatar">{t('conversation.youInitial')}</span><div><h2>{t('conversation.you')}</h2><p>{message.content}</p></div></article>)}
          <p className="execution-note" role="status">{t('conversation.executionPending')}</p>
          <div ref={messagesEnd} />
        </div></div>
      </> : <div className="welcome-scroll"><div className="welcome-content">
        <div className="welcome-heading"><h1>{t('welcome.title')}</h1></div>
      </div></div>}
      <div className="follow-up-composer">{composer}</div>
    </section>
  </div>
}
