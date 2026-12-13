const schemaVersion = 1

export function readPreference(key: string) {
  try {
    // Earlier releases stored the same values under unversioned keys.
    return localStorage.getItem(`${key}.v${schemaVersion}`) ?? localStorage.getItem(key)
  } catch {
    return null
  }
}

export function writePreference(key: string, value: string) {
  try {
    localStorage.setItem(`${key}.v${schemaVersion}`, value)
  } catch {
    // Preferences still apply for the current window when storage is unavailable.
  }
}
