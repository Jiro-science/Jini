import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './controls.css'
import './dialog.css'
import './forms.css'
import './people.css'
import './signing.css'
import './messaging.css'
import App from './App.tsx'

const racine = document.getElementById('root')
if (!racine) throw new Error('Élément #root introuvable')

createRoot(racine).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
