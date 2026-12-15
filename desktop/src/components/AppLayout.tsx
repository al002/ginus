import { useCallback, useEffect, useEffectEvent, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useTextSize, type ThemePreference } from '../theme'
import { availableModels } from '../providers/catalog'
import { useProviders } from '../providers/useProviders'
import { isSavedSession, nextSessionTitle, type Session } from '../types'
import { useSessions } from '../hooks/useSessions'
import { useConversation } from '../conversation/useConversation'
import { Icon } from './Icon'
import type { RunAction } from './RunStatus'
import { SettingsPage, type SettingsSection } from './SettingsPage'
import { SessionWorkspace } from './SessionWorkspace'
import { SessionsPage } from './SessionsPage'
import { Sidebar, type WorkspaceView } from './Sidebar'
import { ToolbarClock } from './ToolbarClock'
import { persistSession } from '../api/sessions'
import { backendSocket, WebSocketCommandError, type ConnectionState } from '../api/websocket'
import { Toast } from './Toast'

type PendingFirstSend = { sessionId: string; text: string }

export function AppLayout({ theme, onThemeChange, connectionState }: {
  theme: ThemePreference
  onThemeChange: (theme: ThemePreference) => void
  connectionState: ConnectionState
}) {
  const { t } = useTranslation()
  const [toast, setToast] = useState<string | null>(null)
  const dismissToast = useCallback(() => setToast(null), [])
  const connected = connectionState === 'connected'
  const { sessions, activeSession, updateSession, newSession: startNewSession, openSession: selectSession, renameSession, deleteSession } = useSessions(connected, key => setToast(t(key)))
  const inFlight = useRef(new Set<string>())
  const [busySessionIds, setBusySessionIds] = useState<ReadonlySet<string>>(() => new Set())
  const firstSend = useRef<PendingFirstSend | null>(null)
  const [view, setView] = useState<WorkspaceView>('workspace')
  const [sidebarOpen, setSidebarOpen] = useState(() => window.matchMedia('(min-width: 768px)').matches)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [settingsSection, setSettingsSection] = useState<SettingsSection>('general')
  const [textSize, setTextSize] = useTextSize()
  const { providers, defaultModel, providerDetailStatus, serviceError, updateProvider, chooseDefault, loadProviderDetail } = useProviders()
  const modelChoices = availableModels(providers)
  const remote = activeSession.remote
  const conversation = useConversation(activeSession.id, connected, Boolean(remote))
  const runActive = Boolean(conversation.activeRun)
  const sessionBusy = busySessionIds.has(activeSession.id)
  const savedChoice = remote && modelChoices.find(choice => choice.model.name === remote.model &&
    providers.some(provider => provider.id === choice.providerId && provider.providerId === remote.providerId))
  const effectiveDefault = remote ? savedChoice?.key ?? null : defaultModel
  const settingsTriggerRef = useRef<HTMLElement | null>(null)
  const [query, setQuery] = useState('')
  const lastProviderError = useRef('')
  const searchRef = useRef<HTMLInputElement>(null)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const mainRef = useRef<HTMLElement>(null)
  const sidebarButtonRef = useRef<HTMLButtonElement>(null)
  const savedSessions = sessions.filter(isSavedSession).sort((a, b) => {
    const activityA = Date.parse(a.remote?.updatedAt ?? '') || a.createdAt
    const activityB = Date.parse(b.remote?.updatedAt ?? '') || b.createdAt
    return activityB - activityA
  })
  const isApple = /Mac|iPhone|iPad/.test(navigator.platform)
  const shortcut = isApple ? '⌘' : 'Ctrl '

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

  function openSettings(section: SettingsSection = 'general') {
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

  function beginSessionOperation(sessionId: string) {
    if (inFlight.current.has(sessionId)) return false
    inFlight.current.add(sessionId)
    setBusySessionIds(new Set(inFlight.current))
    return true
  }

  function finishSessionOperation(sessionId: string) {
    inFlight.current.delete(sessionId)
    setBusySessionIds(new Set(inFlight.current))
  }

  async function sendDraft(text: string) {
    const sessionId = activeSession.id
    try {
      await conversation.submit(text)
      updateSession({
        draft: '',
        remote: activeSession.remote
          ? { ...activeSession.remote, updatedAt: new Date().toISOString() }
          : activeSession.remote,
      })
    } catch (error) {
      if (error instanceof WebSocketCommandError && (error.code === 'run_busy' || error.code === 'run_open')) {
        setToast(t('conversation.runBusy'))
      } else {
        setToast(t(backendSocket.state === 'connected' ? 'conversation.sendError' : 'conversation.waitingForService'))
      }
    } finally {
      finishSessionOperation(sessionId)
    }
  }

  async function editAndSend(id: string, text: string) {
    if (!conversation.subscribed || runActive || !beginSessionOperation(activeSession.id)) return
    try {
      await conversation.edit(id, text)
    } catch {
      setToast(t('conversation.editError'))
    } finally {
      finishSessionOperation(activeSession.id)
    }
  }

  async function resumeStopped(runId: string) {
    if (!conversation.subscribed || runActive || !beginSessionOperation(activeSession.id)) return
    try {
      await conversation.resumeStopped(runId)
    } catch {
      setToast(t('conversation.run.actionError'))
    } finally {
      finishSessionOperation(activeSession.id)
    }
  }

  const sendFirstWhenSubscribed = useEffectEvent(() => {
    const pending = firstSend.current
    if (!pending) return

    const isCurrent = pending.sessionId === activeSession.id
    if (isCurrent && connected && !conversation.error && !conversation.subscribed) return

    firstSend.current = null
    if (isCurrent && connected && conversation.subscribed && !runActive) {
      void sendDraft(pending.text)
      return
    }

    finishSessionOperation(pending.sessionId)
    if (!isCurrent) return
    if (!connected) setToast(t('conversation.waitingForService'))
    else if (runActive) setToast(t('conversation.runBusy'))
    else setToast(t('conversation.subscribeError'))
  })

  useEffect(() => {
    sendFirstWhenSubscribed()
  }, [activeSession.id, connected, conversation.error, conversation.subscribed, runActive])

  async function submitSession() {
    const { id: sessionId, draft, mode, attachments, executionState } = activeSession
    const text = draft.trim()
    if (!text || executionState === 'creating' || runActive || inFlight.current.has(sessionId)) return
    if (attachments.length) {
      setToast(t('context.pendingHint'))
      return
    }
    if (!['agent', 'ask', 'plan'].includes(mode)) {
      setToast(t('conversation.agentRequired'))
      return
    }
    const choice = remote ? savedChoice : modelChoices.find(item => item.key === (activeSession.modelKey ?? effectiveDefault))
    const providerId = choice && providers.find(item => item.id === choice.providerId)?.providerId
    if (!choice?.model.name || !providerId) {
      setToast(t('conversation.modelRequired'))
      return
    }
    if (!connected) {
      setToast(t('conversation.waitingForService'))
      return
    }
    if (remote && !conversation.subscribed) {
      setToast(t(conversation.error ? 'conversation.subscribeError' : 'conversation.waitingForHistory'))
      return
    }

    if (!beginSessionOperation(sessionId)) return
    if (remote) {
      await sendDraft(text)
      return
    }

    const pending = { sessionId, text }
    firstSend.current = pending
    updateSession({ executionState: 'creating' })
    try {
      const saved = await persistSession({
        session_id: sessionId,
        agent_type: mode,
        provider_id: providerId,
        model: choice.model.name,
        title: nextSessionTitle(activeSession.title, text),
      })
      updateSession({ ...saved, executionState: 'idle' })
    } catch {
      updateSession({ executionState: 'idle' })
      if (firstSend.current !== pending) return
      firstSend.current = null
      finishSessionOperation(sessionId)
      setToast(t('conversation.createError'))
    }
  }

  function reconnectService() {
    backendSocket.reconnect()
  }

  async function performRunAction(action: RunAction) {
    const { id } = activeSession
    const run = conversation.activeRun
    if (!conversation.subscribed || !run || run.phase === 'cancelling' || !beginSessionOperation(id)) return

    try {
      await conversation[action]()
      if (action === 'reject') setToast(t('conversation.run.rejected'))
    } catch {
      setToast(t(backendSocket.state === 'connected' ? 'conversation.run.actionError' : 'conversation.waitingForService'))
    } finally {
      finishSessionOperation(id)
    }
  }

  async function renameSessionWithToast(session: Session, title: string) {
    if (session.executionState === 'creating' || inFlight.current.has(session.id)) return
    try { await renameSession(session, title) } catch { setToast(t('sessions.saveError')) }
  }

  async function deleteSessionWithToast(session: Session) {
    if (session.executionState === 'creating' || !beginSessionOperation(session.id)) return
    try {
      // The service blocks new runs and waits for the current run to stop before deleting.
      await deleteSession(session)
    } catch {
      setToast(t('sessions.deleteError'))
    } finally {
      finishSessionOperation(session.id)
    }
  }

  const onShortcut = useEffectEvent((event: KeyboardEvent) => {
    if (document.querySelector('dialog[open], :popover-open')) return
    if (event.defaultPrevented || event.isComposing || settingsOpen) return
    if ((event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey) {
      if (event.key.toLowerCase() === 'k') { event.preventDefault(); showSessions(true) }
      if (event.key.toLowerCase() === 'b') { event.preventDefault(); setSidebarOpen((open) => !open) }
    }
    if (event.key === 'Escape') {
      if (sidebarOpen && !window.matchMedia('(min-width: 768px)').matches) {
        setSidebarOpen(false)
        sidebarButtonRef.current?.focus()
      } else if (!event.repeat && view === 'workspace' && conversation.activeRun && conversation.activeRun.phase !== 'interrupted') {
        event.preventDefault()
        void performRunAction('cancel')
      }
    }
  })

  useEffect(() => {
    const listener = (event: KeyboardEvent) => onShortcut(event)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [])

  return <>
  <div hidden={settingsOpen} className={`app-shell ${sidebarOpen ? 'sidebar-is-open' : ''}`}>
    <a className="skip-link" href="#workspace">{t('layout.skipToContent')}</a>
    {sidebarOpen && <button className="sidebar-backdrop" type="button" tabIndex={-1} aria-label={t('layout.collapseSidebar')} onClick={() => { setSidebarOpen(false); sidebarButtonRef.current?.focus() }} />}
    <Sidebar sessions={savedSessions} activeSession={activeSession} view={view} sidebarOpen={sidebarOpen} shortcut={shortcut} onNewSession={newSession} onSearch={() => showSessions(true)} onShowSessions={() => showSessions()} onOpenSession={openSession} onRenameSession={renameSessionWithToast} onDeleteSession={deleteSessionWithToast} onOpenSettings={() => openSettings()} />
    <div className="shell-main">
      <header className="topbar">
        <div className="topbar-leading">
          <button ref={sidebarButtonRef} type="button" className="icon-button" title={`${t(sidebarOpen ? 'layout.collapseSidebar' : 'layout.openSidebar')} (${shortcut}B)`} aria-label={t(sidebarOpen ? 'layout.collapseSidebar' : 'layout.openSidebar')} aria-controls="app-sidebar" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen((open) => !open)}><Icon name="sidebar" size={17} /></button>
          {view === 'workspace' && <h1 className="topbar-title" title={activeSession.title}>{activeSession.title || t('layout.workspace')}</h1>}
        </div>
        <div className="topbar-trailing">
          <ToolbarClock />
        </div>
      </header>
      <main id="workspace" ref={mainRef} className="workspace-main" tabIndex={-1} aria-label={t('layout.workspace')}>
        {view === 'workspace' ? <SessionWorkspace
          key={activeSession.id}
          session={activeSession}
          messages={conversation.messages}
          busy={sessionBusy}
          activeRun={conversation.activeRun}
          runActionsDisabled={sessionBusy || !conversation.subscribed}
          onRunAction={performRunAction}
          onEdit={runActive || sessionBusy || !conversation.subscribed ? undefined : editAndSend}
          onResumeStopped={runActive || sessionBusy || !conversation.subscribed ? undefined : resumeStopped}
          visible={!settingsOpen}
          modelChoices={modelChoices}
          defaultModel={effectiveDefault}
          onUpdate={updateSession}
          onSubmit={submitSession}
          onSettings={() => openSettings('models')}
          composerRef={composerRef}
        /> : <SessionsPage onRenameSession={renameSessionWithToast} onDeleteSession={deleteSessionWithToast} sessions={savedSessions} query={query} onQueryChange={setQuery} onOpenSession={openSession} onNewSession={newSession} searchRef={searchRef} />}
      </main>
      <footer className="statusbar">
        <span>{t('layout.version')}</span>
        <div className="statusbar-connection">
          <span className={`connection is-${connectionState}`} role="status">
            <span className="connection-dot" aria-hidden="true" />
            <span>{t(`connection.${connectionState}`)}</span>
          </span>
          {!connected && <button type="button" className="text-button" onClick={reconnectService}>{t('connection.retry')}</button>}
        </div>
      </footer>
    </div>
  </div>
  {settingsOpen && <SettingsPage initialSection={settingsSection} theme={theme} onThemeChange={onThemeChange} textSize={textSize} onTextSizeChange={setTextSize} providers={providers} defaultModel={defaultModel} providerDetailStatus={providerDetailStatus} onProviderOpen={loadProviderDetail} onProviderChange={updateProvider} onDefaultChange={chooseDefault} onBack={returnToApp} />}
  <Toast message={toast} onDismiss={dismissToast} />
  </>
}
