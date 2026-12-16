import { SessionActions, type SessionActionsProps } from './SessionActions'
import { useTranslation } from 'react-i18next'
import { formatScheduleTime, recentSessions, type Session } from '../types'
import type { Automation } from '../automations'
import { AutomationSchedule } from './AutomationsPage'
import { Icon } from './Icon'
import { WorkspaceBrand, NavigationItem } from './WorkspaceControls'

export type WorkspaceView = 'workspace' | 'sessions' | 'automations' | 'automation-detail'

export function Sidebar({ sessions, tasks, activeSession, view, sidebarOpen, shortcut, onNewSession, onSearch, onShowAutomations, onShowSessions, onOpenSession, onRenameSession, onDeleteSession, onOpenSettings }: SessionActionsProps & {
  sessions: Session[]
  tasks: Automation[]
  onShowAutomations: (taskId?: string) => void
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
  const recent = recentSessions(sessions)
  return <aside id="app-sidebar" className="rail" inert={!sidebarOpen} aria-label={t('layout.navigation')}>
    <WorkspaceBrand />
    <nav className="rail-nav" aria-label={t('layout.navigation')}>
      <NavigationItem icon="compose" label={t('layout.newSession')} onClick={onNewSession}
        current={view === 'workspace' && !activeSession.remote && !sessions.some(item => item.id === activeSession.id)}>
        <kbd>{shortcut}N</kbd>
      </NavigationItem>
      <NavigationItem icon="search" label={t('layout.search')} onClick={onSearch}><kbd>{shortcut}K</kbd></NavigationItem>
      <NavigationItem icon="history" label={t('layout.allSessions')} current={view === 'sessions'} onClick={onShowSessions}>
        {sessions.length > 0 && <span className="rail-count">{sessions.length}</span>}
      </NavigationItem>
      <NavigationItem icon="clock" label={t('automations.title')} current={view.startsWith('automation')} onClick={() => onShowAutomations()} />
    </nav>
    <div className="rail-section">
      {tasks.length > 0 && <section className="rail-tasks">
        <h2 id="tasks-heading" className="rail-label">{t('automations.scheduled')}</h2>
        <ul className="schedule" aria-labelledby="tasks-heading">
          {tasks.map(task => <li key={task.id} className="schedule-item">
            <button type="button" className="schedule-row" title={task.name} onClick={() => onShowAutomations(task.id)}>
              <span className="rail-task-details">
                <span className="schedule-title">{task.name}</span>
                <span className="schedule-time"><AutomationSchedule task={task} /></span>
              </span>
              {!!task.unreadCount && <span className="rail-count">{task.unreadCount}</span>}
            </button>
          </li>)}
        </ul>
      </section>}
      <h2 id="recent-heading" className="rail-label">{t('layout.recent')}</h2>
      {recent.length ? <ul className="schedule" aria-labelledby="recent-heading">{recent.map((session) => <li key={session.id} className="schedule-item">
        <button type="button" className={`schedule-row ${view === 'workspace' && session.id === activeSession.id ? 'is-current' : ''}`} title={session.title || session.draft || t('layout.newSession')} aria-current={view === 'workspace' && session.id === activeSession.id ? 'page' : undefined} onClick={() => onOpenSession(session.id)}>
          <Icon name={session.remote ? 'chat' : 'pen'} size={14} />
          <span className="schedule-title">{session.title || session.draft || t('layout.newSession')}</span>
          <time className="schedule-time" dateTime={new Date(Date.parse(session.remote?.updatedAt ?? '') || session.createdAt).toISOString()}>{formatScheduleTime(Date.parse(session.remote?.updatedAt ?? '') || session.createdAt, language, yesterday)}</time>
        </button>
        <SessionActions session={session} onRenameSession={onRenameSession} onDeleteSession={onDeleteSession} />
      </li>)}</ul> : <p className="rail-empty">{t('layout.noSessionsHint')}</p>}
    </div>
    <footer className="rail-foot">
      <NavigationItem icon="settings" label={t('layout.settings')} onClick={onOpenSettings}>
        <span className="rail-version">{t('layout.version')}</span>
      </NavigationItem>
    </footer>
  </aside>
}
