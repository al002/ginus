import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import zh from './locales/zh.json'

const languageStorageKey = 'ginus.language'

function savedLanguage() {
  try {
    return localStorage.getItem(languageStorageKey) === 'zh' ? 'zh' : 'en'
  } catch {
    return 'en'
  }
}

i18n.on('languageChanged', (language) => {
  document.documentElement.lang = language
  try {
    localStorage.setItem(languageStorageKey, language)
  } catch {
    // Language switching still works when storage is unavailable.
  }
})

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, zh: { translation: zh } },
  lng: savedLanguage(),
  fallbackLng: 'en',
  supportedLngs: ['en', 'zh'],
  interpolation: { escapeValue: false },
})

export default i18n
