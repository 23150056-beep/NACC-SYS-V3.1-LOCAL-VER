import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import ErrorBoundary from './components/ErrorBoundary.jsx'
import './index.css'
import './glass.css'
import './dark.css'
import { applyGlass } from './utils/glass'
import { applyTheme } from './utils/theme'
import { wakeServer } from './api/client'

// Warm a sleeping hosted API while the bundle and the session check load, on
// whichever route the visit starts at. Sends one request per page load.
wakeServer()
applyGlass()
applyTheme()

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>,
)
