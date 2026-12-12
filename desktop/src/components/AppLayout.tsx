import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useTextSize, type ThemePreference } from '../theme'
import { availableModels } from '../providers/catalog'
import { useProviders } from '../providers/useProviders'
import { isSavedSession, nextSessionTitle } from '../types'
import { useSessions } from '../hooks/useSessions'
import { Icon } from './Icon'
import { SettingsPage } from './SettingsPage'
import { SessionWorkspace } from './SessionWorkspace'
import { SessionsPage } from './SessionsPage'
import { Sidebar, type WorkspaceView } from './Sidebar'
import type { ConnectionState } from '../api/websocket'

export function AppLayout({ theme, onThemeChange, connectionState }: {
  theme: ThemePreference
  onThemeChange: (theme: ThemePreference) => void
  connectionState: ConnectionState
}) {
  const { t } = useTranslation()
  const { sessions, activeSession, updateSession, newSession: startNewSession, openSession: selectSession } = useSessions()
  const [view, setView] = useState<WorkspaceView>('workspace')
  const [sidebarOpen, setSidebarOpen] = useState(() => window.matchMedia('(min-width: 768px)').matches)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [settingsSection, setSettingsSection] = useState<'general' | 'models'>('general')
  const [textSize, setTextSize] = useTextSize()
  const { providers, defaultModel, providerDetailStatus, updateProvider, chooseDefault, loadProviderDetail } = useProviders()
  const modelChoices = availableModels(providers)
  const settingsTriggerRef = useRef<HTMLElement | null>(null)
  const [query, setQuery] = useState('')
  const searchRef = useRef<HTMLInputElement>(null)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const mainRef = useRef<HTMLElement>(null)
  const sidebarButtonRef = useRef<HTMLButtonElement>(null)
  const savedSessions = sessions.filter(isSavedSession)
  const isApple = /Mac|iPhone|iPad/.test(navigator.platform)
  const shortcut = isApple ? '⌘' : 'Ctrl '

  function openSettings(section: 'general' | 'models' = 'general') {
    settingsTriggerRef.current = document.activeElement as HTMLElement | null
    setSettingsSection(section)
    setSettingsOpen(true)
  }

  function returnToApp() {
    setSettingsOpen(false)
    requestAnimationFrame(() => {
      const trigger = settingsTriggerRef.current
      if (trigger?.isConnected) trigger.focus()
      else mainRef.current?.focus()
    })
  }

  function closeMobileSidebar() {
    if (!window.matchMedia('(min-width: 768px)').matches) setSidebarOpen(false)
  }

  function newSession() {
    startNewSession()
    setView('workspace')
    closeMobileSidebar()
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  function openSession(id: string) {
    selectSession(id)
    setView('workspace')
    closeMobileSidebar()
    requestAnimationFrame(() => mainRef.current?.focus())
  }

  function showSessions(focusSearch = false) {
    setView('sessions')
    setQuery('')
    closeMobileSidebar()
    requestAnimationFrame(() => focusSearch ? searchRef.current?.focus() : mainRef.current?.focus())
  }

  function submitSession() {
    const message = activeSession.draft.trim()
    if (!message) return
    // TODO(agent): submit the session and attachment contents to the real agent runtime.
    // TODO(agent-model): resolve session.modelKey or defaultModel and the provider's
    // secure credentials when dispatching; no model request is sent by this UI.
    updateSession({
      title: nextSessionTitle(activeSession.title, message),
      draft: '',
      // Attachment names are only a pending-context UI; they belong to the sent
      // message once ingestion exists, so do not leave them dangling on the composer.
      attachments: [],
      messages: [...activeSession.messages, { id: crypto.randomUUID(), role: 'user', content: message }],
    })
  }

  const onShortcut = useEffectEvent((event: KeyboardEvent) => {
    if (event.defaultPrevented || event.isComposing || settingsOpen) return
    if ((event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey) {
      if (event.key.toLowerCase() === 'k') { event.preventDefault(); showSessions(true) }
      if (event.key.toLowerCase() === 'b') { event.preventDefault(); setSidebarOpen((open) => !open) }
    }
    if (event.key === 'Escape') {
      if (sidebarOpen && !window.matchMedia('(min-width: 768px)').matches) {
        setSidebarOpen(false)
        sidebarButtonRef.current?.focus()
      }
    }
  })

  useEffect(() => {
    const listener = (event: KeyboardEvent) => onShortcut(event)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [])

  return <>
  <div hidden={settingsOpen} className={`app-layout ${sidebarOpen ? 'sidebar-is-open' : ''}`}>
    <a className="skip-link" href="#workspace">{t('layout.skipToContent')}</a>
    {sidebarOpen && <button className="sidebar-backdrop" type="button" tabIndex={-1} aria-label={t('layout.collapseSidebar')} onClick={() => { setSidebarOpen(false); sidebarButtonRef.current?.focus() }} />}
    <Sidebar sessions={savedSessions} activeSession={activeSession} view={view} sidebarOpen={sidebarOpen} shortcut={shortcut} onNewSession={newSession} onSearch={() => showSessions(true)} onShowSessions={() => showSessions()} onOpenSession={openSession} onOpenSettings={() => openSettings()} />
    <div className="app-content">
      <header className="app-toolbar">
        <div className="toolbar-leading">
          <button ref={sidebarButtonRef} type="button" className="icon-button" title={`${t(sidebarOpen ? 'layout.collapseSidebar' : 'layout.openSidebar')} (${shortcut}B)`} aria-label={t(sidebarOpen ? 'layout.collapseSidebar' : 'layout.openSidebar')} aria-controls="app-sidebar" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen((open) => !open)}><Icon name="sidebar" /></button>
          <span className="toolbar-divider" />
          <span className="breadcrumb-workspace">{t('layout.workspace')}</span>
        </div>
      </header>
      <main id="workspace" ref={mainRef} className="workspace-main" tabIndex={-1} aria-label={t('layout.workspace')}>
        {view === 'workspace' ? <SessionWorkspace key={activeSession.id} session={activeSession} visible={!settingsOpen} modelChoices={modelChoices} defaultModel={defaultModel} onUpdate={updateSession} onSubmit={submitSession} onSettings={() => openSettings('models')} composerRef={composerRef} /> : <SessionsPage sessions={savedSessions} query={query} onQueryChange={setQuery} onOpenSession={openSession} onNewSession={newSession} searchRef={searchRef} />}
      </main>
      <footer className="app-statusbar" role="status">
        <span className={`app-connection-status is-${connectionState}`}><span className="status-indicator" aria-hidden="true" />{t(`connection.${connectionState}`)}</span>
        <span>{t('layout.version')}</span>
      </footer>
    </div>
  </div>
  {settingsOpen && <SettingsPage initialSection={settingsSection} theme={theme} onThemeChange={onThemeChange} textSize={textSize} onTextSizeChange={setTextSize} providers={providers} defaultModel={defaultModel} providerDetailStatus={providerDetailStatus} onProviderOpen={loadProviderDetail} onProviderChange={updateProvider} onDefaultChange={chooseDefault} onBack={returnToApp} />}
  </>
}
