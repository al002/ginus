import { flushSync } from 'react-dom'
import { useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Session } from '../types'
import { Icon } from './Icon'
import { positionPopover } from './popover'

export type SessionActionsProps = {
  onRenameSession: (session: Session, title: string) => Promise<void>
  onDeleteSession: (session: Session) => Promise<void>
}

export function SessionActions({ session, onRenameSession, onDeleteSession }: SessionActionsProps & { session: Session }) {
  const { t } = useTranslation()
  const id = useId()
  const trigger = useRef<HTMLButtonElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const [title, setTitle] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [pending, setPending] = useState(false)

  function edit(remove: boolean) {
    menu.current?.hidePopover()
    flushSync(() => {
      setDeleting(remove)
      setTitle(session.title)
    })
    dialog.current?.showModal()
  }

  async function submit() {
    if (pending || (!deleting && !title.trim())) return
    setPending(true)
    try {
      if (deleting) await onDeleteSession(session)
      else if (title.trim() !== session.title) await onRenameSession(session, title.trim())
    } finally {
      setPending(false)
      dialog.current?.close()
      trigger.current?.focus()
    }
  }

  const action = t(deleting ? 'layout.delete' : 'layout.rename')
  return <>
    <button ref={trigger} type="button" className="schedule-more" aria-label={t('layout.sessionActions', { title: session.title || session.draft })} popoverTarget={id}>
      <Icon name="more" size={16} />
    </button>
    <div id={id} ref={menu} popover="auto" className="session-menu" onToggle={event => {
      if (event.newState !== 'open' || !trigger.current) return
      const rect = trigger.current.getBoundingClientRect()
      const edge = positionPopover(event.currentTarget, rect)
      event.currentTarget.style.right = Math.max(edge, window.innerWidth - rect.right) + 'px'
    }}>
      <button type="button" onClick={() => edit(false)}>{t('layout.rename')}</button>
      <div className="session-menu-divider" />
      <button type="button" className="is-danger" onClick={() => edit(true)}>{t('layout.delete')}</button>
    </div>
    <dialog ref={dialog} className="session-dialog" aria-label={action} onCancel={event => { if (pending) event.preventDefault() }}>
      <form onSubmit={event => { event.preventDefault(); void submit() }}>
        {deleting ? <p>{t('sessions.confirmDelete', { title: session.title || session.draft })}</p> :
          <label className="field">{t('sessions.renamePrompt')}
            <input value={title} onChange={event => setTitle(event.target.value)} onFocus={event => event.target.select()} />
          </label>}
        <footer>
          <button type="button" className="button-secondary" disabled={pending} onClick={() => dialog.current?.close()}>{t('sessions.cancel')}</button>
          <button type="submit" className="button-primary" disabled={pending || (!deleting && !title.trim())}>{action}</button>
        </footer>
      </form>
    </dialog>
  </>
}
