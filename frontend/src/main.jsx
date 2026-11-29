import React from 'react'
import ReactDOM from 'react-dom/client'
import { setupCharts } from './theme/charts'
import App from './App.jsx'
import AuthGate from './components/common/AuthGate'

setupCharts()

ReactDOM.createRoot(document.getElementById('root')).render(
  <AuthGate>
    <App />
  </AuthGate>
)
