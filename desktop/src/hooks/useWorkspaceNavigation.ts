import { useEffect, useEffectEvent, useRef, useState } from 'react'
import type { WorkspaceView } from '../components/Sidebar'
import type { SettingsSection } from '../components/SettingsPage'
import type { useSessions } from './useSessions'
import type { Session } from '../types'

export function useWorkspaceNavigation(
  { newSession: startNewSession, openSession: selectSession, snapshotDraft }: ReturnType<typeof useSessions>,
  onEscape: (event: KeyboardEvent) => void,
) {
  const [view, setView] = useState<WorkspaceView>('workspace')
  const [selectedAutomationId, setSelectedAutomationId] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(() => window.matchMedia('(min-width: 768px)').matches)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [settingsSection, setSettingsSection] = useState<SettingsSection>('general')
  const settingsTriggerRef = useRef<HTMLElement | null>(null)
  const [query, setQuery] = useState('')
  const searchRef = useRef<HTMLInputElement>(null)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const mainRef = useRef<HTMLElement>(null)
  const sidebarButtonRef = useRef<HTMLButtonElement>(null)
  const isApple = /Mac|iPhone|iPad/.test(navigator.platform)
  const shortcut = isApple ? '⌘' : 'Ctrl '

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

  function openSession(selection: string | Session) {
    selectSession(selection)
    setView('workspace')
    closeMobileSidebar()
    requestAnimationFrame(() => mainRef.current?.focus())
  }

  function showSessions(focusSearch = false) {
    snapshotDraft()
    setView('sessions')
    setQuery('')
    closeMobileSidebar()
    requestAnimationFrame(() => focusSearch ? searchRef.current?.focus() : mainRef.current?.focus())
  }

  function showAutomations(taskId?: string) {
    snapshotDraft()
    setSelectedAutomationId(taskId ?? null)
    setView(taskId ? 'automation-detail' : 'automations')
    closeMobileSidebar()
    requestAnimationFrame(() => {
      const task = taskId && document.getElementById(`automation-${taskId}`)
      if (task) {
        task.focus()
        task.scrollIntoView({ block: 'nearest' })
      } else {
        mainRef.current?.focus()
      }
    })
  }

  const onShortcut = useEffectEvent((event: KeyboardEvent) => {
    if (document.querySelector('dialog[open], :popover-open')) return
    if (event.defaultPrevented || event.isComposing || settingsOpen) return
    if ((event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey) {
      if (event.key.toLowerCase() === 'n') { event.preventDefault(); if (!event.repeat) newSession() }
      if (event.key.toLowerCase() === 'k') { event.preventDefault(); showSessions(true) }
      if (event.key.toLowerCase() === 'b') { event.preventDefault(); setSidebarOpen((open) => !open) }
    }
    if (event.key === 'Escape') {
      if (sidebarOpen && !window.matchMedia('(min-width: 768px)').matches) {
        setSidebarOpen(false)
        sidebarButtonRef.current?.focus()
      } else if (!event.repeat && view === 'workspace') {
        onEscape(event)
      }
    }
  })

  useEffect(() => {
    const listener = (event: KeyboardEvent) => onShortcut(event)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [])

  return {
    view, selectedAutomationId, sidebarOpen, setSidebarOpen, sidebarButtonRef, shortcut, settingsOpen, settingsSection,
    query, setQuery, searchRef, composerRef, mainRef, newSession, openSession, showSessions,
    showAutomations, openSettings, returnToApp,
  }
}
