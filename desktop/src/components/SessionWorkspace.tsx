import { useTranslation } from 'react-i18next'
import type { UiMessage } from '../conversation/normalize'
import type { ActiveRun } from '../conversation/reducer'
import { Composer, type ComposerProps, type ComposerState } from './Composer'
import { MessageList } from './MessageList'
import { RunStatus, type RunAction } from './RunStatus'
import { Icon } from './Icon'

export type TaskRunBanner = { taskName: string; onReturn: () => void }

type SessionWorkspaceProps = Omit<ComposerProps, 'hasMessages' | 'state'> & {
  busy: boolean
  messages: UiMessage[]
  activeRun: ActiveRun | null
  runActionsDisabled: boolean
  onRunAction: (action: RunAction) => void
  onEdit?: (id: string, text: string) => void
  onResumeStopped?: (runId: string) => void
  taskRunBanner?: TaskRunBanner | null
}

export function SessionWorkspace({ messages, busy, activeRun, runActionsDisabled, onRunAction, onEdit, onResumeStopped, taskRunBanner, ...composerProps }: SessionWorkspaceProps) {
  const { t } = useTranslation()
  const hasMessages = messages.length > 0

  const welcome = !hasMessages && !composerProps.session.remote
  const locked = busy || composerProps.session.executionState === 'creating'
  const state: ComposerState = activeRun?.phase === 'interrupted'
    ? { phase: 'interrupted' }
    : activeRun ? {
        phase: activeRun.phase === 'cancelling' ? 'cancelling' : 'running',
        locked,
        onCancel: runActionsDisabled || activeRun.phase === 'cancelling' ? undefined : () => onRunAction('cancel'),
      }
    : { phase: locked ? 'submitting' : 'idle' }

  return (
    <section className={welcome ? 'record is-new' : 'record'} aria-label={t('layout.conversation')}>
      {taskRunBanner && <div className="task-run-banner">
        <span>{t('automations.taskRunBanner', { name: taskRunBanner.taskName })}</span>
        <button type="button" className="text-button" onClick={taskRunBanner.onReturn}>
          <Icon name="back" size={14} />{t('automations.returnToTasks')}
        </button>
      </div>}
      {!welcome && <MessageList onEdit={onEdit} messages={messages} visible={composerProps.visible} onResume={onResumeStopped} />}
      <div className="composer-dock">
        {welcome && <header className="welcome" data-enter="">
          <AgentGlyph />
          <h1><label htmlFor="session-input">{t('welcome.title')}</label></h1>
        </header>}
        <RunStatus run={activeRun} disabled={runActionsDisabled} onAction={onRunAction} />
        <Composer {...composerProps} hasMessages={hasMessages} state={state} />
      </div>
    </section>
  )
}

// A single set of interlocking orbits, drawn at the current display density.
function AgentGlyph() {
  return <svg className="agent-glyph" viewBox="-2 -8 104 104" fill="none" aria-hidden="true">
    {Array.from({ length: 32 }, (_, i) =>
      <ellipse key={i} cx={50 + 10 * Math.cos(i * Math.PI / 16)} cy="44"
        rx="38" ry="19" transform={`rotate(${i * 5.625 - 42} 50 44)`} />)}
  </svg>
}
