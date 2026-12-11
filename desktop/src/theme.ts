import { useEffect, useState } from 'react'

export type ThemePreference = 'system' | 'light' | 'dark'
const storageKey = 'ginus.theme'

function savedTheme(): ThemePreference {
  try {
    const saved = localStorage.getItem(storageKey)
    if (saved === 'light' || saved === 'dark') return saved
  } catch {
    // System appearance remains available when storage is restricted.
  }
  return 'system'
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
    try {
      // TODO(preferences): synchronize appearance with backend configuration.
      localStorage.setItem(storageKey, preference)
    } catch {
      // Appearance changes still work without persistent storage.
    }
    return () => media.removeEventListener('change', update)
  }, [preference])

  return [preference, setPreference] as const
}

export type TextSize = 'small' | 'standard' | 'large'
const textSizeStorageKey = 'ginus.textSize'
const textScales: Record<TextSize, string> = { small: '0.93', standard: '1', large: '1.15' }

function savedTextSize(): TextSize {
  try {
    const value = localStorage.getItem(textSizeStorageKey)
    if (value === 'small' || value === 'large') return value
  } catch {
    // Standard size is available without persistent storage.
  }
  return 'standard'
}

function applyTextSize(size: TextSize) {
  document.documentElement.style.setProperty('--ui-text-scale', textScales[size])
}

export function useTextSize() {
  const [size, setSize] = useState<TextSize>(savedTextSize)
  useEffect(() => {
    applyTextSize(size)
    try {
      // TODO(preferences): synchronize text size with backend configuration.
      localStorage.setItem(textSizeStorageKey, size)
    } catch {
      // Text size still updates when storage is unavailable.
    }
  }, [size])
  return [size, setSize] as const
}
