import React from 'react'
import ReactDOM from 'react-dom/client'


import App from './App'
import { initializeTheme, ThemeProvider } from './contexts/ThemeContext'
import { installStaleAssetRecovery } from './utils/staleAssetRecovery'
import './styles/base.css'

installStaleAssetRecovery()
initializeTheme()

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </React.StrictMode>
)
