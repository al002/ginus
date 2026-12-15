import { useTranslation } from 'react-i18next'
import type { UiMessage } from '../conversation/normalize'
import type { ActiveRun } from '../conversation/reducer'
import { Composer, type ComposerProps, type ComposerState } from './Composer'
import { MessageList } from './MessageList'
import { RunStatus, type RunAction } from './RunStatus'

type SessionWorkspaceProps = Omit<ComposerProps, 'hasMessages' | 'state'> & {
  busy: boolean
  messages: UiMessage[]
  activeRun: ActiveRun | null
  runActionsDisabled: boolean
  onRunAction: (action: RunAction) => void
  onEdit?: (id: string, text: string) => void
  onResumeStopped?: (runId: string) => void
}

export function SessionWorkspace({ messages, busy, activeRun, runActionsDisabled, onRunAction, onEdit, onResumeStopped, ...composerProps }: SessionWorkspaceProps) {
  const { t } = useTranslation()
  const hasMessages = messages.length > 0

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
    <div className="session-workspace">
      <section className="record" aria-label={t('layout.conversation')}>
        {hasMessages || composerProps.session.remote ? (
          <MessageList onEdit={onEdit} messages={messages} visible={composerProps.visible} onResume={onResumeStopped} />
        ) : (
          <div className="welcome-scroll">
            <div className="reading-column">
              <h1 className="welcome-heading">{t('welcome.title')}</h1>
              <p className="welcome-lede">{t('welcome.description')}</p>
            </div>
          </div>
        )}
        <div className="composer-dock">
          <RunStatus run={activeRun} disabled={runActionsDisabled} onAction={onRunAction} />
          <Composer {...composerProps} hasMessages={hasMessages} state={state} />
        </div>
      </section>
    </div>
  )
}
