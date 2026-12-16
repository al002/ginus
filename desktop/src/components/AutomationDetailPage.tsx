import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Automation } from '../automations'
import { AutomationForm, AutomationSchedule } from './AutomationsPage'
import { FormButton, FormSwitch } from './FormControls'
import { Icon } from './Icon'

export function AutomationDetailPage({ task, onUpdate, onDelete }: {
  task: Automation
  onUpdate: (task: Automation) => void
  onDelete: (taskId: string) => void
}) {
  const { t, i18n } = useTranslation()
  const [editing, setEditing] = useState(false)
  const date = new Intl.DateTimeFormat(i18n.resolvedLanguage, {
    year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
  })

  return <section className="automations-view">
    <div className="automations-content automation-detail">
      <header className="automation-detail-head">
        <h1>{task.name}</h1>
        <div className="automation-detail-actions">
          <FormButton variant="primary" disabled title={t('automations.preview')}>
            <Icon name="play" size={14} />{t('automations.runNow')}
          </FormButton>
          <FormButton onClick={() => setEditing(value => !value)} aria-expanded={editing}>{t(editing ? 'sessions.cancel' : 'automations.edit')}</FormButton>
          <FormButton variant="text" className="automation-detail-delete" onClick={() => onDelete(task.id)}>
            <Icon name="trash" size={14} />{t('automations.delete')}
          </FormButton>
        </div>
      </header>

      <p className="automation-note"><Icon name="info" size={14} />{t('automations.preview')}</p>
      <div className="automation-detail-schedule">
        <FormSwitch checked={task.enabled} label={t(task.enabled ? 'automations.disable' : 'automations.enable')}
          onChange={enabled => {
            // TODO: PATCH /v1/tasks/{task_id}/enabled.
            onUpdate({ ...task, enabled })
          }} />
        <span className="automation-enabled-state">{t(task.enabled ? 'automations.enabled' : 'automations.paused')}</span>
        <span>{t('automations.next', { date: task.enabled ? date.format(task.nextRunAt) : t('automations.notScheduled') })}</span>
        <span className="automation-schedule-divider" aria-hidden="true">·</span>
        <span><AutomationSchedule task={task} /></span>
      </div>

      {editing && <AutomationForm initialTask={task} onCancel={() => setEditing(false)}
        onSave={updated => { onUpdate(updated); setEditing(false) }} />}

      <section className="automation-detail-section" aria-labelledby="automation-instructions">
        <h2 id="automation-instructions">{t('automations.instructions')}</h2>
        <p className="automation-prompt">{task.prompt}</p>
      </section>

      <section className="automation-detail-section" aria-labelledby="automation-history">
        <h2 id="automation-history">{t('automations.history')}</h2>
        <p className="automation-history-hint">{t('automations.historyHint')}</p>
        {task.history?.length ? <ul className="automation-run-list">
          {task.history.map(run => <li className="automation-run" key={run.id}>
            <div>
              <span>{date.format(run.startedAt)} · {t(`automations.runStatus.${run.status}`, { defaultValue: run.status })} · {t(`automations.runSource.${run.source}`)}</span>
              {run.preview && <p>{run.preview}</p>}
            </div>
            <FormButton variant="text" className="automation-open-run" onClick={() => {
              // TODO: Open the run's session using run.sessionId.
            }}>{t('automations.openRun')} <Icon name="chevron" size={14} /></FormButton>
          </li>)}
        </ul> : <p className="automation-history-empty">{t('automations.noRuns')}</p>}
        {/* TODO: Load run history from GET /v1/tasks/{task_id}/sessions. */}
      </section>
    </div>
  </section>
}
