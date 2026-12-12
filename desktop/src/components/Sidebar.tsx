import { useTranslation } from 'react-i18next'
import type { Session } from '../types'
import { BrandMark, Icon } from './Icon'

export type WorkspaceView = 'workspace' | 'sessions'

export function Sidebar({ sessions, activeSession, view, sidebarOpen, shortcut, onNewSession, onSearch, onShowSessions, onOpenSession, onOpenSettings }: {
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
  const { t } = useTranslation()
  return <aside id="app-sidebar" className="app-sidebar" inert={!sidebarOpen} aria-label={t('layout.navigation')}>
    <header className="sidebar-brand"><BrandMark size={30} /><span>Ginus</span><span className="app-edition">{t('layout.desktop')}</span></header>
    <nav className="primary-navigation" aria-label={t('layout.navigation')}>
      <button type="button" className={`nav-item new-session-button ${view === 'workspace' && !activeSession.messages.length ? 'is-selected' : ''}`} onClick={onNewSession}><Icon name="compose" /><span>{t('layout.newSession')}</span><Icon name="plus" size={15} /></button>
      <button type="button" className="nav-item" onClick={onSearch}><Icon name="search" /><span>{t('layout.search')}</span><kbd>{shortcut}K</kbd></button>
      <button type="button" className={`nav-item ${view === 'sessions' ? 'is-selected' : ''}`} aria-current={view === 'sessions' ? 'page' : undefined} onClick={onShowSessions}><Icon name="sessions" /><span>{t('layout.allSessions')}</span>{sessions.length > 0 && <span className="session-count">{sessions.length}</span>}</button>
    </nav>
    <nav className="session-navigation" aria-labelledby="recent-heading">
      <h2 id="recent-heading" className="section-label">{t('layout.recent')}</h2>
      {sessions.length ? <ul>{sessions.map((session) => <li key={session.id}>
        <button type="button" className={`recent-session ${view === 'workspace' && session.id === activeSession.id ? 'is-selected' : ''}`} title={session.title || session.draft || t('layout.newSession')} aria-current={view === 'workspace' && session.id === activeSession.id ? 'page' : undefined} onClick={() => onOpenSession(session.id)}>
          <Icon name="chat" size={16} /><span>{session.title || session.draft || t('layout.newSession')}</span>
        </button>
      </li>)}</ul> : <div className="sidebar-empty"><p>{t('layout.noSessions')}</p><span>{t('layout.noSessionsHint')}</span></div>}
    </nav>
    <footer className="sidebar-footer">
      <button type="button" className="nav-item" onClick={onOpenSettings}><Icon name="settings" /><span>{t('layout.settings')}</span></button>
      <div className="workspace-identity"><span className="workspace-avatar">G</span><div><strong>{t('layout.personalWorkspace')}</strong><span>{t('layout.localWorkspace')}</span></div></div>
    </footer>
  </aside>
}
