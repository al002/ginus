import { useTranslation } from 'react-i18next'
import type { ActiveRun } from '../conversation/reducer.ts'

export type RunAction = 'cancel' | 'resume' | 'dismiss'

export function RunStatus({ run, disabled, onAction }: {
  run: ActiveRun | null
  disabled: boolean
  onAction: (action: RunAction) => void
}) {
  const { t } = useTranslation()
  if (!run || run.phase !== 'interrupted') return null

  return (
    <div className="run-status" role="status">
      <p>{t('conversation.run.interrupted')}</p>
      <div className="run-actions">
        <button type="button" className="text-button" disabled={disabled} onClick={() => onAction('resume')}>
          {t('conversation.run.resume')}
        </button>
        <button type="button" className="text-button" disabled={disabled} onClick={() => onAction('dismiss')}>
          {t('conversation.run.dismiss')}
        </button>
      </div>
    </div>
  )
}
