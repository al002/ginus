import { useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { frequencies, previewNextRun, type Automation, type Frequency } from '../automations'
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
  })
}

export function AutomationForm({ initialTask, onSave, onCancel }: {
  initialTask?: Automation
  onSave: (task: Automation) => void
  onCancel: () => void
}) {
  const { t } = useTranslation()
  const [frequency, setFrequency] = useState<Frequency>(initialTask?.frequency ?? 'daily')
  const [selectedDay, setSelectedDay] = useState(String(initialTask?.weekday ?? 1))
  const [name, setName] = useState(initialTask?.name ?? '')
  const [prompt, setPrompt] = useState(initialTask?.prompt ?? '')
  const [localTime, setLocalTime] = useState(initialTask?.localTime ?? '09:00')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!name.trim() || !prompt.trim()) return
    const weekday = frequency === 'weekly' ? Number(selectedDay) : null
    // TODO: POST /v1/tasks for creation or PUT /v1/tasks/{id} for edits.
    onSave({
      ...initialTask,
      id: initialTask?.id ?? crypto.randomUUID(),
      name: name.trim(),
      prompt: prompt.trim(),
      localTime,
      frequency,
      weekday,
      nextRunAt: previewNextRun(localTime, frequency, weekday, new Date()),
      runCount: initialTask?.runCount ?? 0,
      enabled: initialTask?.enabled ?? true,
    })
  }

  return <form className="automation-form" aria-labelledby="new-automation" onSubmit={submit}>
    <h2 id="new-automation">{t(initialTask ? 'automations.edit' : 'automations.new')}</h2>
    <SettingsInput autoFocus required maxLength={160} aria-label={t('automations.name')} placeholder={t('automations.nameHint')}
      value={name} onChange={event => setName(event.target.value)} />
    <FormTextarea required maxLength={100000} rows={2} aria-label={t('automations.prompt')} placeholder={t('automations.promptHint')}
      value={prompt} onChange={event => setPrompt(event.target.value)} />
    <div className="automation-fields">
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
    <div className="automation-actions">
      <FormButton type="submit" variant="primary" disabled={!name.trim() || !prompt.trim()}>{t(initialTask ? 'automations.save' : 'automations.create')}</FormButton>
      <FormButton type="button" variant="text" onClick={onCancel}>{t('sessions.cancel')}</FormButton>
    </div>
  </form>
}

export function AutomationsPage({ tasks, onCreate, onOpen, onDelete }: {
  tasks: Automation[]
  onCreate: (task: Automation) => void
  onOpen: (taskId: string) => void
  onDelete: (taskId: string) => void
}) {
  const { t, i18n } = useTranslation()
  const [creating, setCreating] = useState(false)
  const newButton = useRef<HTMLButtonElement>(null)
  const date = new Intl.DateTimeFormat(i18n.resolvedLanguage, { dateStyle: 'medium', timeStyle: 'short', hour12: false })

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
        <FormButton type="button" ref={newButton} aria-expanded={creating} onClick={() => setCreating(!creating)}>
          <Icon name="plus" size={15} />{t('automations.new')}
        </FormButton>
      </header>
      <p className="automation-note"><Icon name="info" size={14} />{t('automations.catchUp')}</p>
      {creating && <AutomationForm onCancel={closeForm} onSave={task => { onCreate(task); closeForm() }} />}
      {tasks.length > 0 ? <ul className="automation-list" aria-label={t('automations.scheduled')}>
        {tasks.map(task => <li className="automation-task" key={task.id} id={`automation-${task.id}`} tabIndex={-1}>
          <button type="button" className="automation-task-open" onClick={() => onOpen(task.id)}>
            <span className="automation-task-title">{task.name}</span>
            <span className="automation-task-summary"><Icon name="clock" size={14} />
              <span><AutomationSchedule task={task} /> · {t('automations.next', { date: date.format(task.nextRunAt) })} · {t('automations.runs', { count: task.runCount })}</span>
            </span>
          </button>
          <FormButton type="button" variant="text" className="icon-button automation-delete" aria-label={t('automations.deleteTask', { name: task.name })}
            title={t('automations.delete')} onClick={() => onDelete(task.id)}><Icon name="trash" size={15} /></FormButton>
        </li>)}
      </ul> : !creating && <p className="automation-empty">{t('automations.empty')}</p>}
      {(creating || tasks.length > 0) && <p className="automation-note">{t('automations.preview')}</p>}
    </div>
  </section>
}
