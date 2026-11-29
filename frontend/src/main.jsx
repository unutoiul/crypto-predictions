import React from 'react'
import ReactDOM from 'react-dom/client'
import Highcharts from 'highcharts'
import HighchartsAccessibility from 'highcharts/modules/accessibility'
import App from './App.jsx'

// Keyboard navigation and screen-reader descriptions for every chart in the app.
if (typeof HighchartsAccessibility === 'function') {
  HighchartsAccessibility(Highcharts)
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <App />
)
