import type { RefObject } from 'react'
import { useTranslation } from 'react-i18next'
import { sessionSearchText, type Session } from '../types'
import { Icon } from './Icon'

export function SessionsPage({ sessions, query, onQueryChange, onOpenSession, onNewSession, searchRef }: {
  sessions: Session[]
  query: string
  onQueryChange: (query: string) => void
  onOpenSession: (id: string) => void
  onNewSession: () => void
  searchRef: RefObject<HTMLInputElement | null>
}) {
  const { t } = useTranslation()
  const needle = query.toLocaleLowerCase()
  const visibleSessions = sessions.filter((session) => sessionSearchText(session).includes(needle))
  return <section className="sessions-page">
    <div className="sessions-page-heading"><h1>{t('layout.allSessions')}</h1><button type="button" className="button-primary" onClick={onNewSession}><Icon name="plus" size={16} />{t('layout.newSession')}</button></div>
    <label className="session-search"><Icon name="search" /><span className="sr-only">{t('layout.search')}</span><input ref={searchRef} type="search" value={query} onChange={(event) => onQueryChange(event.target.value)} placeholder={t('sessions.searchPlaceholder')} /></label>
    {visibleSessions.length ? <ul className="session-list">{visibleSessions.map((session) => <li key={session.id}><button type="button" onClick={() => onOpenSession(session.id)}><span className="session-list-icon"><Icon name="chat" size={20} /></span><span className="session-list-text"><strong>{session.title || session.draft || t('layout.newSession')}</strong><span>{t(`modes.${session.mode}`)} · {t(session.messages.length ? 'sessions.saved' : 'sessions.draft')}</span></span><Icon name="chevron" size={16} /></button></li>)}</ul> : <div className="sessions-empty"><Icon name="sessions" size={32} /><h2>{t(query ? 'sessions.noResults' : 'sessions.empty')}</h2><p>{t(query ? 'sessions.noResultsHint' : 'sessions.emptyHint')}</p>{!query && <button type="button" className="button-secondary" onClick={onNewSession}>{t('layout.newSession')}<Icon name="arrowRight" size={16} /></button>}</div>}
  </section>
}
