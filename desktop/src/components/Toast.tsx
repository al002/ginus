import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Icon } from './Icon'

export function Toast({ message, onDismiss }: { message: string | null; onDismiss: () => void }) {
  const { t } = useTranslation()
  useEffect(() => {
    if (!message) return
    const timer = window.setTimeout(onDismiss, 4500)
    return () => window.clearTimeout(timer)
  }, [message, onDismiss])

  if (!message) return null
  return <div className="toast" role="status" aria-live="polite">
    <span>{message}</span>
    <button type="button" className="toast-close" aria-label={t('common.close')} onClick={onDismiss}><Icon name="close" size={16} /></button>
  </div>
}
