import type { Session, SessionMode } from './types.ts'

export const frequencies = ['daily', 'weekdays', 'weekly'] as const
export type Frequency = typeof frequencies[number]

export type AutomationConfig = {
  name: string
  prompt: string
  providerId: string
  model: string
  agentType: SessionMode
  localTime: string
  frequency: Frequency
  weekday: number | null
  timezone: string
  enabled: boolean
}

export type Automation = {
  id: string
  nextRunAt: Date | null
} & AutomationConfig

export type AutomationRun = {
  session: Session
  status: string
}
