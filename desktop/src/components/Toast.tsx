import { useEffect } from 'react'

export function Toast({ message, onDismiss }: { message: string | null; onDismiss: () => void }) {
  useEffect(() => {
    if (!message) return
    const timer = window.setTimeout(onDismiss, 4500)
    return () => window.clearTimeout(timer)
  }, [message, onDismiss])

  if (!message) return null
  return <div className="toast" role="status" aria-live="polite">
    <span>{message}</span>
    <button type="button" className="toast-close" aria-label="Dismiss" onClick={onDismiss}>×</button>
  </div>
}
