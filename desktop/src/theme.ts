import { useEffect, useState } from 'react'
import { readPreference, writePreference } from './preferences'

export type ThemePreference = 'system' | 'light' | 'dark'
const storageKey = 'ginus.theme'

function savedTheme(): ThemePreference {
  const saved = readPreference(storageKey)
  return saved === 'light' || saved === 'dark' ? saved : 'system'
}

function applyTheme(preference: ThemePreference) {
  const dark = preference === 'dark' ||
    (preference === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}

// Apply before the first React render so the splash uses the correct appearance.
export function initializeTheme() {
  applyTheme(savedTheme())
  applyTextSize(savedTextSize())
}

export function useTheme() {
  const [preference, setPreference] = useState<ThemePreference>(savedTheme)

  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const update = () => applyTheme(preference)
    update()
    media.addEventListener('change', update)
    writePreference(storageKey, preference)
    return () => media.removeEventListener('change', update)
  }, [preference])

  return [preference, setPreference] as const
}

export type TextSize = 'small' | 'standard' | 'large'
const textSizeStorageKey = 'ginus.textSize'
const textScales: Record<TextSize, string> = { small: '0.93', standard: '1', large: '1.15' }

function savedTextSize(): TextSize {
  const saved = readPreference(textSizeStorageKey)
  return saved === 'small' || saved === 'large' ? saved : 'standard'
}

function applyTextSize(size: TextSize) {
  document.documentElement.style.setProperty('--ui-text-scale', textScales[size])
}

export function useTextSize() {
  const [size, setSize] = useState<TextSize>(savedTextSize)
  useEffect(() => {
    applyTextSize(size)
    writePreference(textSizeStorageKey, size)
  }, [size])
  return [size, setSize] as const
}
