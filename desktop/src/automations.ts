export const frequencies = ['daily', 'weekdays', 'weekly'] as const
export type Frequency = typeof frequencies[number]

export type Automation = {
  id: string
  name: string
  prompt: string
  localTime: string
  frequency: Frequency
  weekday: number | null
  enabled: boolean
  nextRunAt: Date
  runCount: number
  lastStatus?: string
  unreadCount?: number
  history?: AutomationRun[]
}

export type AutomationRun = {
  id: string
  sessionId: string
  startedAt: Date
  status: string
  source: 'schedule' | 'manual'
  preview?: string
}

// TODO: Use next_run_at from /v1/tasks when the preview is connected to the scheduler.
export function previewNextRun(localTime: string, frequency: Frequency, weekday: number | null, now: Date) {
  const [hour, minute] = localTime.split(':').map(Number)
  for (let offset = 0; offset <= 14; offset++) {
    const date = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset, hour, minute)
    const day = date.getDay() || 7
    if (frequency === 'weekly' && day !== weekday) continue
    if (frequency === 'weekdays' && day > 5) continue
    // Skip a nonexistent wall time during a daylight saving transition.
    if (date > now && date.getHours() === hour && date.getMinutes() === minute) return date
  }
  throw new Error('Invalid automation schedule')
}
