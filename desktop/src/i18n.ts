import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import zh from './locales/zh.json'
import { readPreference, writePreference } from './preferences'

const languageStorageKey = 'ginus.language'

i18n.on('languageChanged', (language) => {
  document.documentElement.lang = language
  writePreference(languageStorageKey, language)
})

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, zh: { translation: zh } },
  lng: readPreference(languageStorageKey) === 'zh' ? 'zh' : 'en',
  fallbackLng: 'en',
  supportedLngs: ['en', 'zh'],
  interpolation: { escapeValue: false },
})

export default i18n
