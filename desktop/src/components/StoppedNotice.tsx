import { useTranslation } from 'react-i18next'
import { Icon } from './Icon'

export function StoppedNotice({ onResume }: { onResume?: () => void }) {
  const { t } = useTranslation()
  return (
    <div className="stopped-notice">
      <p className="message-stopped" role="status">You stopped</p>
      <button type="button" className="message-resume" onClick={onResume} disabled={!onResume}>
        <Icon name="refresh" size={14} />{t('conversation.run.resume')}
      </button>
    </div>
  )
}
