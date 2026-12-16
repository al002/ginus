import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Automation, AutomationConfig, AutomationRun } from '../automations'
import type { Session } from '../types'
import type { Provider } from '../providers/types'
import { listTaskSessionPage } from '../api/tasks'
import { AutomationForm, AutomationSchedule, DeleteAutomationButton } from './AutomationsPage'
import { FormButton, FormSwitch } from './FormControls'
import { Icon } from './Icon'

export function AutomationDetailPage({ task, providers, defaultModel, onUpdate, onSetEnabled, onDelete, onRunNow, onOpenRun }: {
  providers: Provider[]
  defaultModel: string | null
  task: Automation
  onUpdate: (taskId: string, config: AutomationConfig) => Promise<boolean>
  onSetEnabled: (taskId: string, enabled: boolean) => Promise<boolean>
  onDelete: (taskId: string) => Promise<void>
  onRunNow: (task: Automation) => Promise<boolean>
  onOpenRun: (session: Session) => void
}) {
  const { t, i18n } = useTranslation()
  const [editing, setEditing] = useState(false)
  const [changingEnabled, setChangingEnabled] = useState(false)
  const [history, setHistory] = useState<AutomationRun[]>([])
  const [historyCursor, setHistoryCursor] = useState<string | null>(null)
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyLoadingMore, setHistoryLoadingMore] = useState(false)
  const [historyError, setHistoryError] = useState(false)
  const [runningNow, setRunningNow] = useState(false)
  const date = new Intl.DateTimeFormat(i18n.resolvedLanguage, {
    year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: task.timezone,
  })

  useEffect(() => {
    const controller = new AbortController()
    listTaskSessionPage(task.id, undefined, controller.signal).then(page => {
      if (controller.signal.aborted) return
      setHistoryError(false)
      setHistory(page.items)
      setHistoryCursor(page.nextCursor)
    }).catch(() => {
      if (!controller.signal.aborted) setHistoryError(true)
    }).finally(() => {
      if (!controller.signal.aborted) setHistoryLoading(false)
    })
    return () => controller.abort()
  }, [task.id])

  async function loadMoreHistory() {
    if (!historyCursor || historyLoadingMore) return
    setHistoryLoadingMore(true)
    setHistoryError(false)
    try {
      const page = await listTaskSessionPage(task.id, historyCursor)
      setHistory(previous => [...previous, ...page.items])
      setHistoryCursor(page.nextCursor)
    } catch {
      setHistoryError(true)
    } finally {
      setHistoryLoadingMore(false)
    }
  }

  return <section className="automations-view">
    <div className="automations-content automation-detail">
      <header className="automation-detail-head">
        <h1>{task.name}</h1>
        <div className="automation-detail-actions">
          <FormButton variant="primary" disabled={runningNow || editing} onClick={async () => {
            setRunningNow(true)
            try { await onRunNow(task) } finally { setRunningNow(false) }
          }}>
            <Icon name="play" size={14} />{t(runningNow ? 'automations.runningNow' : 'automations.runNow')}
          </FormButton>
          <FormButton disabled={changingEnabled || editing} onClick={() => setEditing(true)} aria-expanded={editing}>{t('automations.edit')}</FormButton>
          <DeleteAutomationButton task={task} onDelete={onDelete} disabled={changingEnabled || editing} />
        </div>
      </header>

      <p className="automation-note"><Icon name="info" size={14} />{t('automations.catchUp')}</p>
      <div className="automation-detail-schedule">
        <FormSwitch checked={task.enabled} label={t(task.enabled ? 'automations.disable' : 'automations.enable')}
          disabled={changingEnabled || editing} onChange={async enabled => {
            setChangingEnabled(true)
            try { await onSetEnabled(task.id, enabled) } finally { setChangingEnabled(false) }
          }} />
        <span className="automation-enabled-state">{t(task.enabled ? 'automations.enabled' : 'automations.paused')}</span>
        <span>{t('automations.next', { date: task.enabled && task.nextRunAt ? date.format(task.nextRunAt) : t('automations.notScheduled') })}</span>
        <span className="automation-schedule-divider" aria-hidden="true">·</span>
        <span><AutomationSchedule task={task} /></span>
      </div>

      {editing && <AutomationForm initialTask={task} providers={providers} defaultModel={defaultModel} onClose={() => setEditing(false)}
        onSave={updated => onUpdate(task.id, updated)} />}

      <section className="automation-detail-section" aria-labelledby="automation-instructions">
        <h2 id="automation-instructions">{t('automations.instructions')}</h2>
        <p className="automation-prompt">{task.prompt}</p>
      </section>

      <section className="automation-detail-section" aria-labelledby="automation-history">
        <h2 id="automation-history">{t('automations.history')}</h2>
        <p className="automation-history-hint">{t('automations.historyHint')}</p>
        {historyLoading && <p role="status">{t('automations.historyLoading')}</p>}
        {!historyLoading && !historyError && !history.length && <p className="automation-history-empty">{t('automations.noRuns')}</p>}
        {history.length > 0 && <ul className="automation-run-list">
          {history.map(({ session, status }) => <li className="automation-run" key={session.id}>
            <button type="button" className="automation-run-open" onClick={() => onOpenRun(session)}>
              <span className="automation-run-copy">
              <span>{date.format(session.createdAt)} · {t(`automations.runStatus.${status}`, { defaultValue: status })}
                {session.remote?.taskRunSource && <> · {t(`automations.runSource.${session.remote.taskRunSource}`)}</>}
              </span>
              {session.title && <span>{session.title}</span>}
              </span>
              <span className="automation-run-link">{t('automations.openRun')} <Icon name="chevron" size={14} /></span>
            </button>
          </li>)}
        </ul>}
        {historyError && <p className="automation-history-empty">{t('automations.historyError')}</p>}
        {historyCursor && <FormButton onClick={loadMoreHistory} disabled={historyLoadingMore}>
          {t(historyLoadingMore ? 'automations.historyLoading' : 'automations.loadMoreHistory')}
        </FormButton>}
      </section>
    </div>
  </section>
}
