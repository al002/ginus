import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useTextSize, type ThemePreference } from '../theme'
import { useProviders } from '../providers/useProviders'
import { listedSessions } from '../types'
import { useSessions } from '../hooks/useSessions'
import { useSessionCommands } from '../hooks/useSessionCommands'
import { useWorkspaceNavigation } from '../hooks/useWorkspaceNavigation'
import { Icon } from './Icon'
import { SessionWorkspace } from './SessionWorkspace'
import { SessionsPage } from './SessionsPage'
import { Sidebar } from './Sidebar'
import { AutomationsPage } from './AutomationsPage'
import { AutomationDetailPage } from './AutomationDetailPage'
import type { Automation } from '../automations'
import { ToolbarClock } from './ToolbarClock'
import { backendSocket, type ConnectionState } from '../api/websocket'
import { Toast } from './Toast'

const SettingsPage = lazy(() => import('./SettingsPage').then(module => ({ default: module.SettingsPage })))

export function AppLayout({ theme, onThemeChange, connectionState }: {
  theme: ThemePreference
  onThemeChange: (theme: ThemePreference) => void
  connectionState: ConnectionState
}) {
  const { t } = useTranslation()
  // TODO: Load GET /v1/tasks and use task history for run counts, last status and unread badges.
  const [tasks, setTasks] = useState<Automation[]>([])
  const [toast, setToast] = useState<string | null>(null)
  const dismissToast = useCallback(() => setToast(null), [])
  const connected = connectionState === 'connected'
  const [textSize, setTextSize] = useTextSize()
  const { providers, defaultModel, providerDetailStatus, serviceError, updateProvider, chooseDefault, loadProviderDetail } = useProviders(connected)
  const sessionState = useSessions(connected, key => setToast(t(key)))
  const { activeSession, sessions, drafts, updateSession } = sessionState
  const { onRenameSession, onDeleteSession, ...workspace } = useSessionCommands(
    sessionState, connected, providers, defaultModel, setToast,
  )
  const {
    view, selectedAutomationId, sidebarOpen, setSidebarOpen, sidebarButtonRef, shortcut, settingsOpen, settingsSection,
    query, setQuery, searchRef, composerRef, mainRef, newSession, openSession, showSessions,
    showAutomations, openSettings, returnToApp,
  } = useWorkspaceNavigation(sessionState, event => {
    if (workspace.activeRun && workspace.activeRun.phase !== 'interrupted') {
      event.preventDefault()
      void workspace.onRunAction('cancel')
    }
  })
  const visibleSessions = listedSessions(sessions)
  const lastProviderError = useRef('')
  const providerError = Object.entries(providerDetailStatus)
    .filter(([, status]) => status === 'error')
    .map(([id]) => id)
    .join(',') || (serviceError ? 'service' : '')
  useEffect(() => {
    if (!providerError) {
      lastProviderError.current = ''
      return
    }
    if (providerError === lastProviderError.current) return
    lastProviderError.current = providerError
    setToast(t('providers.serviceError'))
  }, [providerError, t])

  const selectedAutomation = tasks.find(task => task.id === selectedAutomationId)
  function updateAutomation(updated: Automation) {
    setTasks(previous => previous.map(task => task.id === updated.id ? updated : task))
  }
  function deleteAutomation(taskId: string) {
    // TODO: DELETE /v1/tasks/{task_id}.
    setTasks(previous => previous.filter(task => task.id !== taskId))
    showAutomations()
  }

  return <>
  <div hidden={settingsOpen} className={`app-shell ${sidebarOpen ? 'sidebar-is-open' : ''}`}>
    <a className="skip-link" href="#workspace">{t('layout.skipToContent')}</a>
    {sidebarOpen && <button className="sidebar-backdrop" type="button" tabIndex={-1} aria-label={t('layout.collapseSidebar')} onClick={() => { setSidebarOpen(false); sidebarButtonRef.current?.focus() }} />}
    <Sidebar sessions={visibleSessions} activeSession={activeSession} view={view} sidebarOpen={sidebarOpen} shortcut={shortcut}
      tasks={tasks} onShowAutomations={showAutomations}
      onNewSession={newSession} onSearch={() => showSessions(true)} onShowSessions={() => showSessions()} onOpenSession={openSession} onRenameSession={onRenameSession} onDeleteSession={onDeleteSession} onOpenSettings={() => openSettings()} />
    <div className="shell-main">
      <header className="topbar">
        <div className="topbar-leading">
          <button ref={sidebarButtonRef} type="button" className="icon-button" title={`${t(sidebarOpen ? 'layout.collapseSidebar' : 'layout.openSidebar')} (${shortcut}B)`} aria-label={t(sidebarOpen ? 'layout.collapseSidebar' : 'layout.openSidebar')} aria-controls="app-sidebar" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen((open) => !open)}><Icon name="sidebar" size={17} /></button>
          {view === 'automation-detail'
            ? <button className="text-button" type="button" onClick={() => showAutomations()}><Icon name="back" size={15} />{t('automations.title')}</button>
            : <span className="topbar-title" title={view === 'workspace' && activeSession.title || undefined}>
                {view === 'workspace' ? activeSession.title || t('layout.newSession') : t('layout.workspace')}
              </span>}
        </div>
        <div className="topbar-trailing">
          <ToolbarClock />
          <span className={`connection is-${connectionState}`} role="status">
            <span className="connection-dot" aria-hidden="true" />
            <span>{t(`connection.${connectionState}`)}</span>
          </span>
          {!connected && <button type="button" className="icon-button" title={t('connection.retry')}
            aria-label={t('connection.retry')} onClick={() => backendSocket.reconnect()}><Icon name="refresh" size={16} /></button>}
        </div>
      </header>
      <main id="workspace" ref={mainRef} className="workspace-main" tabIndex={-1} aria-label={t('layout.workspace')}>
        {view === 'workspace' && <SessionWorkspace
          key={activeSession.id}
          session={activeSession}
          {...workspace}
          drafts={drafts}
          visible={!settingsOpen}
          onUpdate={updateSession}
          onSettings={() => openSettings('models')}
          composerRef={composerRef}
        />}
        {view === 'automations' && <AutomationsPage tasks={tasks} onCreate={task => setTasks(previous => [task, ...previous])}
          onOpen={showAutomations} onDelete={deleteAutomation} />}
        {view === 'automation-detail' && selectedAutomation && <AutomationDetailPage task={selectedAutomation}
          onUpdate={updateAutomation} onDelete={deleteAutomation} />}
        {view === 'automation-detail' && !selectedAutomation && <AutomationsPage tasks={tasks}
          onCreate={task => setTasks(previous => [task, ...previous])} onOpen={showAutomations} onDelete={deleteAutomation} />}
        {view === 'sessions' && <SessionsPage onRenameSession={onRenameSession} onDeleteSession={onDeleteSession} sessions={visibleSessions} query={query} onQueryChange={setQuery} onOpenSession={openSession} onNewSession={newSession} searchRef={searchRef} />}
      </main>
    </div>
  </div>
  {settingsOpen && <Suspense fallback={<span role="status">{t('layout.settings')}</span>}><SettingsPage initialSection={settingsSection} theme={theme} onThemeChange={onThemeChange} textSize={textSize} onTextSizeChange={setTextSize} providers={providers} defaultModel={defaultModel} providerDetailStatus={providerDetailStatus} onProviderOpen={loadProviderDetail} onProviderChange={updateProvider} onDefaultChange={chooseDefault} onBack={returnToApp} /></Suspense>}
  <Toast message={toast} onDismiss={dismissToast} />
  </>
}
