import { useEffect, useState } from 'react'
import { AppLayout } from './components/AppLayout'
import { SplashScreen } from './components/SplashScreen'
import { useTheme } from './theme'
import { backendSocket, type ConnectionState } from './api/websocket'
import './App.css'

const STARTUP_TIMEOUT_MS = 3_000

export default function App() {
  const [startupTimedOut, setStartupTimedOut] = useState(false)
  // Whether the local service has ever answered; once a connection exists the
  // shell is useful even if the service later drops (the status bar reports it).
  const [serviceReached, setServiceReached] = useState(() => backendSocket.state === 'connected')
  const [connectionState, setConnectionState] = useState<ConnectionState>(backendSocket.state)
  const [theme, setTheme] = useTheme()

  useEffect(() => {
    const unsubscribe = backendSocket.onStateChange((state) => {
      setConnectionState(state)
      if (state === 'connected') setServiceReached(true)
    })
    backendSocket.start()
    return () => {
      unsubscribe()
      backendSocket.stop()
    }
  }, [])

  useEffect(() => {
    const timer = window.setTimeout(() => setStartupTimedOut(true), STARTUP_TIMEOUT_MS)
    return () => window.clearTimeout(timer)
  }, [])

  // Add future initialization requirements here; the timeout always remains the upper bound.
  const startupReady = serviceReached

  return !startupReady && !startupTimedOut
    ? <SplashScreen />
    : <AppLayout theme={theme} onThemeChange={setTheme} connectionState={connectionState} />
}
