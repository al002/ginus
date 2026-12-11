import { useTranslation } from 'react-i18next'
import { BrandMark } from './Icon'

export function SplashScreen() {
  const { t } = useTranslation()
  return <main className="splash-screen" aria-label={t('splash.starting')} aria-busy="true">
    <div className="splash-identity">
      <BrandMark size={76} />
      <h1>Ginus</h1>
      <p>{t('splash.tagline')}</p>
      <div className="splash-progress" role="status"><span className="sr-only">{t('splash.starting')}</span></div>
    </div>
    <span className="splash-caption">{t('splash.caption')}</span>
  </main>
}
