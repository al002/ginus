import { flushSync } from 'react-dom'
import { useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Session } from '../types'
import { Icon } from './Icon'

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
    <button ref={trigger} type="button" className="schedule-more" aria-label={t('layout.sessionActions', { title: session.title || session.draft })} popoverTarget={id}
      onClick={event => {
        const rect = event.currentTarget.getBoundingClientRect()
        if (menu.current) {
          menu.current.style.right = Math.max(6, window.innerWidth - rect.right) + 'px'
          menu.current.style.top = Math.max(6, rect.bottom + 104 > window.innerHeight ? rect.top - 98 : rect.bottom + 2) + 'px'
        }
      }}><Icon name="more" size={16} /></button>
    <div id={id} ref={menu} popover="auto" className="session-menu">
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
