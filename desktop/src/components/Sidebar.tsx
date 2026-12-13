import { SessionActions, type SessionActionsProps } from './SessionActions'
import { useTranslation } from 'react-i18next'
import { formatScheduleTime, type Session } from '../types'
import { BrandMark, Icon } from './Icon'

export type WorkspaceView = 'workspace' | 'sessions'

export function Sidebar({ sessions, activeSession, view, sidebarOpen, shortcut, onNewSession, onSearch, onShowSessions, onOpenSession, onRenameSession, onDeleteSession, onOpenSettings }: SessionActionsProps & {
  sessions: Session[]
  activeSession: Session
  view: WorkspaceView
  sidebarOpen: boolean
  shortcut: string
  onNewSession: () => void
  onSearch: () => void
  onShowSessions: () => void
  onOpenSession: (id: string) => void
  onOpenSettings: () => void
}) {
  const { t, i18n } = useTranslation()
  const language = i18n.resolvedLanguage === 'zh' ? 'zh-CN' : 'en-US'
  const yesterday = t('sessions.yesterday')
  return <aside id="app-sidebar" className="rail" inert={!sidebarOpen} aria-label={t('layout.navigation')}>
    <header className="rail-brand"><BrandMark size={24} /><strong>Ginus</strong><span className="rail-edition">{t('layout.desktop')}</span></header>
    <nav className="rail-nav" aria-label={t('layout.navigation')}>
      <button type="button" className={`rail-row rail-row-primary ${view === 'workspace' && !activeSession.remote ? 'is-current' : ''}`} onClick={onNewSession}><Icon name="plus" size={15} /><span>{t('layout.newSession')}</span></button>
      <button type="button" className="rail-row" onClick={onSearch}><Icon name="search" size={15} /><span>{t('layout.search')}</span><kbd>{shortcut}K</kbd></button>
      <button type="button" className={`rail-row ${view === 'sessions' ? 'is-current' : ''}`} aria-current={view === 'sessions' ? 'page' : undefined} onClick={onShowSessions}><Icon name="sessions" size={15} /><span>{t('layout.allSessions')}</span>{sessions.length > 0 && <span className="rail-count">{sessions.length}</span>}</button>
    </nav>
    <div className="rail-section">
      <h2 id="recent-heading" className="rail-label">{t('layout.recent')}</h2>
      {sessions.length ? <ul className="schedule" aria-labelledby="recent-heading">{sessions.map((session) => <li key={session.id} className="schedule-item">
        <button type="button" className={`schedule-row ${view === 'workspace' && session.id === activeSession.id ? 'is-current' : ''}`} title={session.title || session.draft || t('layout.newSession')} aria-current={view === 'workspace' && session.id === activeSession.id ? 'page' : undefined} onClick={() => onOpenSession(session.id)}>
          <span className="schedule-title">{session.title || session.draft || t('layout.newSession')}</span>
          <time className="schedule-time" dateTime={new Date(Date.parse(session.remote?.updatedAt ?? '') || session.createdAt).toISOString()}>{formatScheduleTime(Date.parse(session.remote?.updatedAt ?? '') || session.createdAt, language, yesterday)}</time>
        </button>
        <SessionActions session={session} onRenameSession={onRenameSession} onDeleteSession={onDeleteSession} />
      </li>)}</ul> : <div className="rail-empty"><p>{t('layout.noSessions')}</p><span>{t('layout.noSessionsHint')}</span></div>}
    </div>
    <footer className="rail-foot">
      <button type="button" className="rail-row" onClick={onOpenSettings}><Icon name="settings" size={15} /><span>{t('layout.settings')}</span></button>
      <div className="rail-identity"><span className="identity-mark">G</span><span className="identity-copy"><strong>{t('layout.personalWorkspace')}</strong><span>{t('layout.localWorkspace')}</span></span></div>
    </footer>
  </aside>
}
