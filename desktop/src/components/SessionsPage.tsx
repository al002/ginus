import { SessionActions, type SessionActionsProps } from './SessionActions'
import { useState, type RefObject } from 'react'
import { useTranslation } from 'react-i18next'
import { sessionSearchText, type Session } from '../types'
import { Icon } from './Icon'

export function SessionsPage({ sessions, query, onQueryChange, onOpenSession, onNewSession, searchRef, onRenameSession, onDeleteSession }: SessionActionsProps & {
  sessions: Session[]
  query: string
  onQueryChange: (query: string) => void
  onOpenSession: (id: string) => void
  onNewSession: () => void
  searchRef: RefObject<HTMLInputElement | null>
}) {
  const { t, i18n } = useTranslation()
  const language = i18n.resolvedLanguage === 'zh' ? 'zh-CN' : 'en-US'
  const yesterday = t('sessions.yesterday')
  const needle = query.trim().toLocaleLowerCase()
  const visibleSessions = sessions.filter((session) => sessionSearchText(session).includes(needle))
  const [today] = useState(() => new Date())
  const yesterdayDate = new Date(today)
  yesterdayDate.setDate(today.getDate() - 1)
  const dateLabel = new Intl.DateTimeFormat(language, { year: 'numeric', month: 'short', day: 'numeric' })
  const clock = new Intl.DateTimeFormat(language, { hour: '2-digit', minute: '2-digit', hour12: false })
  const groups = new Map<string, Session[]>()
  for (const session of visibleSessions) {
    const activityAt = Date.parse(session.remote?.updatedAt ?? '') || session.createdAt
    const date = new Date(activityAt)
    const label = date.toDateString() === today.toDateString() ? t('sessions.today')
      : date.toDateString() === yesterdayDate.toDateString() ? yesterday : dateLabel.format(date)
    const rows = groups.get(label)
    if (rows) rows.push(session)
    else groups.set(label, [session])
  }
  return <section className="sessions-view">
    <header className="sessions-head">
      <h1>{t('layout.allSessions')}</h1>
      <button type="button" className="button-primary" onClick={onNewSession}><Icon name="plus" size={15} />{t('layout.newSession')}</button>
    </header>
    <label className="search-field"><Icon name="search" size={15} /><span className="sr-only">{t('layout.search')}</span><input ref={searchRef} type="search" value={query} onChange={(event) => onQueryChange(event.target.value)} placeholder={t('sessions.searchPlaceholder')} /></label>
    {groups.size ? Array.from(groups, ([label, rows]) => (
      <section key={label} className="session-group">
        <h2>{label}</h2>
        <ul>{rows.map(session => (
          <li className="schedule-item" key={session.id}>
            <button type="button" className="session-link" onClick={() => onOpenSession(session.id)}>
              <span className="schedule-title">{session.title || session.draft || t('layout.newSession')}</span>
              {session.executionState !== 'idle'
                ? <span className={session.executionState}>{t(`sessions.${session.executionState}`)}</span>
                : !session.remote && <span>{t('sessions.draft')}</span>}
              <time dateTime={new Date(Date.parse(session.remote?.updatedAt ?? '') || session.createdAt).toISOString()}>{clock.format(Date.parse(session.remote?.updatedAt ?? '') || session.createdAt)}</time>
            </button>
            <SessionActions session={session} onRenameSession={onRenameSession} onDeleteSession={onDeleteSession} />
          </li>
        ))}</ul>
      </section>
    )) : <div className="sessions-empty"><h2>{t(query ? 'sessions.noResults' : 'sessions.empty')}</h2><p>{t(query ? 'sessions.noResultsHint' : 'sessions.emptyHint')}</p>{!query && <button type="button" className="button-secondary" onClick={onNewSession}>{t('layout.newSession')}<Icon name="arrowRight" size={15} /></button>}</div>}
  </section>
}
