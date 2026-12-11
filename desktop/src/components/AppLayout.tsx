import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useTextSize, type ThemePreference } from '../theme'
import { availableModels, useProviders } from '../providers'
import { createSession, type Session } from '../types'
import { BrandMark, Icon } from './Icon'
import { SettingsPage } from './SettingsPage'
import { SessionWorkspace } from './SessionWorkspace'
import type { ConnectionState } from '../api/websocket'

type View = 'workspace' | 'sessions'

export function AppLayout({ theme, onThemeChange, connectionState }: {
  theme: ThemePreference
  onThemeChange: (theme: ThemePreference) => void
  connectionState: ConnectionState
}) {
  const { t } = useTranslation()
  const [sessions, setSessions] = useState<Session[]>(() => [createSession()])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [view, setView] = useState<View>('workspace')
  const [sidebarOpen, setSidebarOpen] = useState(() => window.matchMedia('(min-width: 768px)').matches)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [settingsSection, setSettingsSection] = useState<'general' | 'models'>('general')
  const [textSize, setTextSize] = useTextSize()
  const { providers, defaultModel, updateProvider, chooseDefault, loadProviderDetail } = useProviders()
  const modelChoices = availableModels(providers)
  const settingsTriggerRef = useRef<HTMLElement | null>(null)
  const [query, setQuery] = useState('')
  const searchRef = useRef<HTMLInputElement>(null)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const mainRef = useRef<HTMLElement>(null)
  const sidebarButtonRef = useRef<HTMLButtonElement>(null)
  const activeSession = sessions.find((session) => session.id === activeId) ?? sessions[0]
  const savedSessions = sessions.filter((session) => session.title || session.draft.trim() || session.attachments.length)
  const visibleSessions = savedSessions.filter((session) => `${session.title} ${session.draft} ${session.messages.join(' ')}`.toLocaleLowerCase().includes(query.toLocaleLowerCase()))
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

  function updateSession(patch: Partial<Session>) {
    setSessions((previous) => previous.map((session) => session.id === activeSession.id ? { ...session, ...patch } : session))
  }

  function closeMobileSidebar() {
    if (!window.matchMedia('(min-width: 768px)').matches) setSidebarOpen(false)
  }

  function newSession() {
    const empty = sessions.find((session) => !session.title && !session.draft && !session.attachments.length)
    const session = empty ?? createSession()
    if (!empty) setSessions((previous) => [session, ...previous])
    setActiveId(session.id)
    setView('workspace')
    closeMobileSidebar()
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  function openSession(id: string) {
    setActiveId(id)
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
    // TODO(agent): submit the session and file contents to the real agent runtime.
    // TODO(agent-model): resolve session.modelKey or defaultModel and the provider's
    // secure credentials when dispatching; no model request is sent by this UI.
    updateSession({ title: activeSession.title || message.split('\n')[0], draft: '', messages: [...activeSession.messages, message] })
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
    <aside id="app-sidebar" className="app-sidebar" inert={!sidebarOpen} aria-label={t('layout.navigation')}>
      <header className="sidebar-brand"><BrandMark size={30} /><span>Ginus</span><span className="app-edition">{t('layout.desktop')}</span></header>
      <nav className="primary-navigation" aria-label={t('layout.navigation')}>
        <button type="button" className={`nav-item new-session-button ${view === 'workspace' && !activeSession.messages.length ? 'is-selected' : ''}`} onClick={newSession}><Icon name="compose" /><span>{t('layout.newSession')}</span><Icon name="plus" size={15} /></button>
        <button type="button" className="nav-item" onClick={() => showSessions(true)}><Icon name="search" /><span>{t('layout.search')}</span><kbd>{shortcut}K</kbd></button>
        <button type="button" className={`nav-item ${view === 'sessions' ? 'is-selected' : ''}`} aria-current={view === 'sessions' ? 'page' : undefined} onClick={() => showSessions()}><Icon name="sessions" /><span>{t('layout.allSessions')}</span>{savedSessions.length > 0 && <span className="session-count">{savedSessions.length}</span>}</button>
      </nav>
      <nav className="session-navigation" aria-labelledby="recent-heading">
        <h2 id="recent-heading" className="section-label">{t('layout.recent')}</h2>
        {savedSessions.length ? <ul>{savedSessions.map((session) => <li key={session.id}>
          <button type="button" className={`recent-session ${view === 'workspace' && session.id === activeSession.id ? 'is-selected' : ''}`} title={session.title || session.draft || t('layout.newSession')} aria-current={view === 'workspace' && session.id === activeSession.id ? 'page' : undefined} onClick={() => openSession(session.id)}>
            <Icon name="chat" size={16} /><span>{session.title || session.draft || t('layout.newSession')}</span>
          </button>
        </li>)}</ul> : <div className="sidebar-empty"><p>{t('layout.noSessions')}</p><span>{t('layout.noSessionsHint')}</span></div>}
      </nav>
      <footer className="sidebar-footer">
        <button type="button" className="nav-item" onClick={() => openSettings()}><Icon name="settings" /><span>{t('layout.settings')}</span></button>
        <div className="workspace-identity"><span className="workspace-avatar">G</span><div><strong>{t('layout.personalWorkspace')}</strong><span>{t('layout.localWorkspace')}</span></div></div>
      </footer>
    </aside>
    <div className="app-content">
      <header className="app-toolbar">
        <div className="toolbar-leading">
          <button ref={sidebarButtonRef} type="button" className="icon-button" title={`${t(sidebarOpen ? 'layout.collapseSidebar' : 'layout.openSidebar')} (${shortcut}B)`} aria-label={t(sidebarOpen ? 'layout.collapseSidebar' : 'layout.openSidebar')} aria-controls="app-sidebar" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen((open) => !open)}><Icon name="sidebar" /></button>
          <span className="toolbar-divider" />
          <span className="breadcrumb-workspace">{t('layout.workspace')}</span>
        </div>
      </header>
      <main id="workspace" ref={mainRef} className="workspace-main" tabIndex={-1} aria-label={t('layout.workspace')}>
        {view === 'workspace' ? <SessionWorkspace key={activeSession.id} session={activeSession} visible={!settingsOpen} modelChoices={modelChoices} defaultModel={defaultModel} onUpdate={updateSession} onSubmit={submitSession} onSettings={() => openSettings('models')} composerRef={composerRef} /> : <section className="sessions-page">
          <div className="sessions-page-heading"><h1>{t('layout.allSessions')}</h1><button type="button" className="button-primary" onClick={newSession}><Icon name="plus" size={16} />{t('layout.newSession')}</button></div>
          <label className="session-search"><Icon name="search" /><span className="sr-only">{t('layout.search')}</span><input ref={searchRef} type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t('sessions.searchPlaceholder')} /></label>
          {visibleSessions.length ? <ul className="session-list">{visibleSessions.map((session) => <li key={session.id}><button type="button" onClick={() => openSession(session.id)}><span className="session-list-icon"><Icon name="chat" size={20} /></span><span className="session-list-text"><strong>{session.title || session.draft || t('layout.newSession')}</strong><span>{t(`modes.${session.mode}`)} · {t(session.messages.length ? 'sessions.saved' : 'sessions.draft')}</span></span><Icon name="chevron" size={16} /></button></li>)}</ul> : <div className="sessions-empty"><Icon name="sessions" size={32} /><h2>{t(query ? 'sessions.noResults' : 'sessions.empty')}</h2><p>{t(query ? 'sessions.noResultsHint' : 'sessions.emptyHint')}</p>{!query && <button type="button" className="button-secondary" onClick={newSession}>{t('layout.newSession')}<Icon name="arrowRight" size={16} /></button>}</div>}
        </section>}
      </main>
      <footer className="app-statusbar" role="status">
        <span className={`app-connection-status is-${connectionState}`}><span className="status-indicator" aria-hidden="true" />{t(`connection.${connectionState}`)}</span>
        <span>{t('layout.version')}</span>
      </footer>
    </div>
  </div>
  {settingsOpen && <SettingsPage initialSection={settingsSection} theme={theme} onThemeChange={onThemeChange} textSize={textSize} onTextSizeChange={setTextSize} providers={providers} defaultModel={defaultModel} onProviderOpen={loadProviderDetail} onProviderChange={updateProvider} onDefaultChange={chooseDefault} onBack={returnToApp} />}
  </>
}
