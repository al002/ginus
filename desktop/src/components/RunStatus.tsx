import { useTranslation } from 'react-i18next'
import type { ActiveRun } from '../conversation/reducer.ts'

export type RunAction = 'cancel' | 'resume' | 'dismiss'

export function RunStatus({ run, disabled, onAction }: {
  run: ActiveRun | null
  disabled: boolean
  onAction: (action: RunAction) => void
}) {
  const { t } = useTranslation()
  if (!run) return null

  const interrupted = run.phase === 'interrupted'
  const cancelling = run.phase === 'cancelling'
  const description = run.phase === 'tool' && run.toolName
    ? t('conversation.run.usingTool', { name: run.toolName })
    : t(`conversation.run.${run.phase}`)

  return (
    <div className="run-status">
      <p role="status">{description}</p>
      <div className="run-actions">
        {interrupted ? <>
          <button type="button" className="text-button" disabled={disabled} onClick={() => onAction('resume')}>
            {t('conversation.run.resume')}
          </button>
          <button type="button" className="text-button" disabled={disabled} onClick={() => onAction('dismiss')}>
            {t('conversation.run.dismiss')}
          </button>
        </> : (
          <button type="button" className="text-button" disabled={disabled || cancelling} onClick={() => onAction('cancel')}>
            {t('conversation.run.cancel')}
          </button>
        )}
      </div>
    </div>
  )
}
