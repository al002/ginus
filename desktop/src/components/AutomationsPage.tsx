import { useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { frequencies, type Automation, type AutomationConfig, type Frequency } from '../automations'
import { availableModels } from '../providers/catalog'
import type { Provider } from '../providers/types'
import { EmptyState } from './WorkspaceControls'
import { Icon } from './Icon'
import { Dropdown } from './Dropdown'
import { FormButton, FormTextarea } from './FormControls'
import { SettingsInput } from './SettingsControls'

const weekdays = [1, 2, 3, 4, 5, 6, 7]

export function AutomationSchedule({ task }: { task: Automation }) {
  const { t } = useTranslation()
  return t(`automations.schedule.${task.frequency}`, {
    time: task.localTime,
    day: task.weekday && t(`automations.days.${task.weekday}`),
    timezone: task.timezone,
  })
}

export function AutomationForm({ initialTask, providers, defaultModel, onSave, onClose }: {
  initialTask?: Automation
  providers: Provider[]
  defaultModel: string | null
  onSave: (task: AutomationConfig) => Promise<boolean>
  onClose: () => void
}) {
  const { t } = useTranslation()
  const [frequency, setFrequency] = useState<Frequency>(initialTask?.frequency ?? 'daily')
  const [selectedDay, setSelectedDay] = useState(String(initialTask?.weekday ?? 1))
  const [name, setName] = useState(initialTask?.name ?? '')
  const [prompt, setPrompt] = useState(initialTask?.prompt ?? '')
  const [localTime, setLocalTime] = useState(initialTask?.localTime ?? '09:00')
  const [selectedModelKey, setSelectedModelKey] = useState('')
  const [saving, setSaving] = useState(false)

  const timezone = initialTask?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone ?? 'UTC'
  const models = availableModels(providers.filter(provider => provider.providerId))
  const initialModel = initialTask
    ? models.find(choice => choice.model.name === initialTask.model && providers.some(provider =>
        provider.id === choice.providerId && provider.providerId === initialTask.providerId))
    : models.find(choice => choice.key === defaultModel) ?? models[0]
  const model = selectedModelKey ? models.find(choice => choice.key === selectedModelKey) : initialModel
  const providerId = model && providers.find(provider => provider.id === model.providerId)?.providerId
  const canSave = Boolean(name.trim() && prompt.trim() && localTime && providerId && !saving)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canSave || !model || !providerId) return
    const weekday = frequency === 'weekly' ? Number(selectedDay) : null
    setSaving(true)
    try {
      const saved = await onSave({
        name: name.trim(),
        prompt: prompt.trim(),
        providerId,
        model: model.model.name,
        agentType: initialTask?.agentType ?? 'agent',
        localTime,
        frequency,
        weekday,
        timezone,
        enabled: initialTask?.enabled ?? true,
      })
      if (saved) onClose()
    } finally {
      setSaving(false)
    }
  }

  return <form className="automation-form" aria-labelledby="automation-form-title" onSubmit={submit}>
    <h2 id="automation-form-title">{t(initialTask ? 'automations.edit' : 'automations.new')}</h2>
    <SettingsInput autoFocus required maxLength={160} aria-label={t('automations.name')} placeholder={t('automations.nameHint')}
      value={name} onChange={event => setName(event.target.value)} />
    <FormTextarea required maxLength={100000} rows={2} aria-label={t('automations.prompt')} placeholder={t('automations.promptHint')}
      value={prompt} onChange={event => setPrompt(event.target.value)} />
    <div className="automation-fields">
      <div><span>{t('automations.model')}</span>
        <Dropdown label={t('automations.model')} value={model?.key ?? ''} onChange={setSelectedModelKey}
          options={models.map(choice => ({ value: choice.key, label: choice.providerName + ' / ' + choice.model.name }))} />
      </div>
      <label>{t('automations.time')}<SettingsInput type="time" name="localTime" value={localTime} onChange={event => setLocalTime(event.target.value)} required /></label>
      <div>
        <span>{t('automations.repeat')}</span>
        <Dropdown<Frequency> label={t('automations.repeat')} value={frequency} onChange={setFrequency}
          options={frequencies.map(value => ({ value, label: t(`automations.frequency.${value}`) }))} />
      </div>
      {frequency === 'weekly' && <div>
        <span>{t('automations.weekday')}</span>
        <Dropdown label={t('automations.weekday')} value={selectedDay} onChange={setSelectedDay}
          options={weekdays.map(day => ({ value: String(day), label: t(`automations.days.${day}`) }))} />
      </div>}
    </div>
    <p className="automation-history-hint">{t('automations.timezoneHint', { timezone })}</p>
    {!model && <p role="status">{t(models.length ? 'automations.modelUnavailable' : 'automations.modelRequired')}</p>}
    <div className="automation-actions">
      <FormButton type="submit" variant="primary" disabled={!canSave}>{t(saving ? 'automations.saving' : initialTask ? 'automations.save' : 'automations.create')}</FormButton>
      <FormButton type="button" variant="text" disabled={saving} onClick={onClose}>{t('sessions.cancel')}</FormButton>
    </div>
  </form>
}

export function DeleteAutomationButton({ task, onDelete, compact, disabled }: {
  task: Automation
  onDelete: (id: string) => Promise<void>
  compact?: boolean
  disabled?: boolean
}) {
  const { t } = useTranslation()
  const dialog = useRef<HTMLDialogElement>(null)
  const [pending, setPending] = useState(false)

  async function confirmDelete() {
    if (pending) return
    setPending(true)
    try {
      await onDelete(task.id)
    } finally {
      setPending(false)
      dialog.current?.close()
    }
  }

  return <>
    <FormButton variant="text" className={compact ? 'icon-button automation-delete' : 'automation-detail-delete'}
      aria-label={t('automations.deleteTask', { name: task.name })} title={t('automations.delete')}
      disabled={disabled} onClick={() => dialog.current?.showModal()}>
      <Icon name="trash" size={15} />{!compact && t('automations.delete')}
    </FormButton>
    <dialog ref={dialog} className="session-dialog" aria-label={t('automations.delete')}
      onCancel={event => { if (pending) event.preventDefault() }}>
      <p>{t('automations.confirmDelete', { name: task.name })}</p>
      <footer>
        <FormButton disabled={pending} onClick={() => dialog.current?.close()}>{t('sessions.cancel')}</FormButton>
        <FormButton variant="primary" disabled={pending} onClick={confirmDelete}>{t('automations.delete')}</FormButton>
      </footer>
    </dialog>
  </>
}

export function AutomationsPage({ tasks, providers, defaultModel, loading, onCreate, onOpen, onDelete }: {
  tasks: Automation[]
  providers: Provider[]
  defaultModel: string | null
  loading: boolean
  onCreate: (task: AutomationConfig) => Promise<boolean>
  onOpen: (taskId: string) => void
  onDelete: (taskId: string) => Promise<void>
}) {
  const { t, i18n } = useTranslation()
  const [creating, setCreating] = useState(false)
  const newButton = useRef<HTMLButtonElement>(null)
  function closeForm() {
    setCreating(false)
    newButton.current?.focus()
  }

  return <section className="automations-view">
    <div className="automations-content">
      <header className="automations-head">
        <div>
          <h1>{t('automations.title')}</h1>
          <p>{t('automations.description')}</p>
        </div>
        <FormButton variant="primary" ref={newButton} aria-expanded={creating} onClick={() => setCreating(!creating)}>
          <Icon name="plus" size={15} />{t('automations.new')}
        </FormButton>
      </header>
      <p className="automation-note"><Icon name="info" size={14} />{t('automations.catchUp')}</p>
      {creating && <AutomationForm providers={providers} defaultModel={defaultModel} onClose={closeForm} onSave={onCreate} />}
      {tasks.length > 0 ? <ul className="automation-list" aria-label={t('automations.scheduled')}>
        {tasks.map(task => <li className="automation-task" key={task.id} id={`automation-${task.id}`} tabIndex={-1}>
          <button type="button" className="automation-task-open" onClick={() => onOpen(task.id)}>
            <span className="automation-task-title">{task.name}</span>
            <span className="automation-task-summary"><Icon name="clock" size={14} />
              <span><AutomationSchedule task={task} /> · {t('automations.next', { date: task.enabled && task.nextRunAt
                ? new Intl.DateTimeFormat(i18n.resolvedLanguage, { dateStyle: 'medium', timeStyle: 'short', hour12: false, timeZone: task.timezone }).format(task.nextRunAt)
                : t('automations.notScheduled') })}</span>
            </span>
          </button>
          <DeleteAutomationButton task={task} onDelete={onDelete} compact />
        </li>)}
      </ul> : loading ? <p role="status">{t('automations.loading')}</p> : !creating && <EmptyState icon="clock" title={t('automations.empty')} />}
    </div>
  </section>
}
