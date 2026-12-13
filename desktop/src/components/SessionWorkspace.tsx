import { useTranslation } from 'react-i18next'
import type { UiMessage } from '../conversation/normalize'
import type { ActiveRun } from '../conversation/reducer'
import { Composer, type ComposerProps } from './Composer'
import { MessageList } from './MessageList'
import { RunStatus, type RunAction } from './RunStatus'

type SessionWorkspaceProps = Omit<ComposerProps, 'hasMessages' | 'runActive'> & {
  messages: UiMessage[]
  activeRun: ActiveRun | null
  runActionsDisabled: boolean
  onRunAction: (action: RunAction) => void
}

export function SessionWorkspace({ messages, activeRun, runActionsDisabled, onRunAction, ...composerProps }: SessionWorkspaceProps) {
  const { t } = useTranslation()
  const hasMessages = messages.length > 0
  const composer = <Composer {...composerProps} hasMessages={hasMessages} runActive={Boolean(activeRun)} />

  return (
    <div className="session-workspace">
      <section className="record" aria-label={t('layout.conversation')}>
        {hasMessages || composerProps.session.remote ? <>
          <MessageList messages={messages} visible={composerProps.visible} />
          <div className="composer-dock">
            <RunStatus run={activeRun} disabled={runActionsDisabled} onAction={onRunAction} />
            {composer}
          </div>
        </> : (
          <div className="welcome-scroll">
            <div className="reading-column">
              <h1 className="welcome-heading">{t('welcome.title')}</h1>
              <p className="welcome-lede">{t('welcome.description')}</p>
              {composer}
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
