import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './controls.css'
import './dialog.css'
import './forms.css'
import './people.css'
import './signing.css'
import './messaging.css'
import './bubbles.css'
import { limitAmounts } from './amountLimit.ts'
import App from './App.tsx'
import { arrive } from './signin.ts'

const racine = document.getElementById('root')
if (!racine) throw new Error('Élément #root introuvable')

limitAmounts(document)

const arrival = arrive()
if (arrival !== 'leaving')
  createRoot(racine).render(
    <StrictMode>
      {arrival === 'page' ? (
        <App />
      ) : (
        <main className="page">
          <h1>C'est bien vous</h1>
          <p>Vous pouvez fermer cette fenêtre : Jini continue dans la première.</p>
        </main>
      )}
    </StrictMode>,
  )
