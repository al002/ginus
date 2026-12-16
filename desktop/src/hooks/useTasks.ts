import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { createTask, deleteTask, listTasks, replaceTask, setTaskEnabled } from '../api/tasks'
import type { Automation, AutomationConfig } from '../automations'

export function useTasks(connected: boolean, page: string | null, onError: (key: string) => void) {
  const [tasks, setTasks] = useState<Automation[]>([])
  const [loaded, setLoaded] = useState(false)
  const revision = useRef(0)
  const report = useEffectEvent(onError)

  useEffect(() => {
    if (!connected) return
    const controller = new AbortController()
    const { signal } = controller
    async function refresh() {
      // A write that finishes during the read invalidates the entire snapshot.
      while (!signal.aborted) {
        const before = revision.current
        const items = await listTasks(signal)
        if (before !== revision.current) continue
        if (!signal.aborted) setTasks(items)
        break
      }
    }
    refresh().catch(() => {
      if (!signal.aborted) report('automations.loadError')
    }).finally(() => {
      if (!signal.aborted) setLoaded(true)
    })
    return () => controller.abort()
  }, [connected, page])

  async function save(request: Promise<Automation>, errorKey: string) {
    try {
      const saved = await request
      revision.current++
      setTasks(items => [saved, ...items.filter(item => item.id !== saved.id)])
      return true
    } catch {
      onError(errorKey)
      return false
    }
  }

  async function remove(id: string) {
    try {
      await deleteTask(id)
      revision.current++
      setTasks(items => items.filter(item => item.id !== id))
      return true
    } catch {
      onError('automations.deleteError')
      return false
    }
  }

  return {
    tasks, loading: connected && !loaded, remove,
    create: (config: AutomationConfig) => save(createTask(config), 'automations.createError'),
    update: (id: string, config: AutomationConfig) => save(replaceTask(id, config), 'automations.saveError'),
    setEnabled: (id: string, enabled: boolean) => save(setTaskEnabled(id, enabled), 'automations.enabledError'),
  }
}
