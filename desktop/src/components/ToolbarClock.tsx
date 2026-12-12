import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

/** The station clock: date and time in tabular numerals, refreshed each half minute. */
export function ToolbarClock() {
  const { t, i18n } = useTranslation()
  const [now, setNow] = useState(() => new Date())

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 15_000)
    return () => window.clearInterval(timer)
  }, [])

  const language = i18n.resolvedLanguage === 'zh' ? 'zh-CN' : 'en-US'
  const date = new Intl.DateTimeFormat(language, { month: 'numeric', day: 'numeric', weekday: 'short' }).format(now)
  const time = new Intl.DateTimeFormat(language, { hour: '2-digit', minute: '2-digit', hour12: false }).format(now)

  return <time className="toolbar-clock" dateTime={now.toISOString()} aria-label={t('layout.clock')}>{date} · {time}</time>
}
