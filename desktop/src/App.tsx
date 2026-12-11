import { useEffect, useState } from 'react'
import { AppLayout } from './components/AppLayout'
import { SplashScreen } from './components/SplashScreen'
import { useTheme } from './theme'
import { backendSocket } from './api/websocket'
import './App.css'

const SPLASH_DURATION_MS = 500

export default function App() {
  const [starting, setStarting] = useState(true)
  const [theme, setTheme] = useTheme()

  useEffect(() => {
    backendSocket.start()
    return () => backendSocket.stop()
  }, [])

  useEffect(() => {
    // Temporary startup gate: show the splash for 500ms after mounting.
    // TODO(startup): replace this timer with real initialization (backend readiness,
    // configuration, credentials, and workspace restoration), including retry/error states.
    const timer = window.setTimeout(() => setStarting(false), SPLASH_DURATION_MS)
    // React StrictMode and unmounts must not leave a pending startup callback.
    return () => window.clearTimeout(timer)
  }, [])

  return starting
    ? <SplashScreen />
    : <AppLayout theme={theme} onThemeChange={setTheme} />
}
