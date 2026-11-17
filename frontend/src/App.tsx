import { useEffect, useState } from 'react'

import { fetchTodo, type Todo } from './api'
import TodoList from './pages/Todo'

import Account from './pages/Account'
import BootstrapReview from './pages/BootstrapReview'
import Budgets from './pages/Budgets'
import Capital from './pages/Capital'
import Commitments from './pages/Commitments'
import Decisions from './pages/Decisions'
import Departments from './pages/Departments'
import Directory from './pages/Directory'
import Expenses from './pages/Expenses'
import Files from './pages/Files'
import Loans from './pages/Loans'
import Programs from './pages/Programs'
import Revenues from './pages/Revenues'
import Sheet from './pages/Sheet'
import SignIn from './pages/SignIn'

type ApiStatus = 'checking' | 'up' | 'down'

const LABELS: Record<ApiStatus, string> = {
  checking: 'Vérification en cours…',
  up: 'Opérationnelle',
  down: 'Indisponible',
}

async function fetchApiStatus(signal: AbortSignal): Promise<ApiStatus> {
  try {
    const response = await fetch('/api/health', { signal })
    if (!response.ok) return 'down'
    const body: unknown = await response.json()
    const ok = typeof body === 'object' && body !== null && 'status' in body && body.status === 'ok'
    return ok ? 'up' : 'down'
  } catch {
    return 'down'
  }
}

// Aiguillage minimal sur le chemin (sans dépendance) : Caddy renvoie l'application pour toute
// route inconnue, la page est choisie ici.
export default function App() {
  switch (window.location.pathname) {
    case '/account':
      return <Account />
    case '/sign-in':
      return <SignIn />
    case '/directory':
      return <Directory />
    case '/departments':
      return <Departments />
    case '/capital':
      return <Capital />
    case '/expenses':
      return <Expenses />
    case '/fiche':
      return <Sheet />
    case '/programmes':
      return <Programs />
    case '/prets':
      return <Loans />
    case '/budgets':
      return <Budgets />
    case '/engagements':
      return <Commitments />
    case '/revenues':
      return <Revenues />
    case '/decisions':
      return <Decisions />
    case '/files':
      return <Files />
    case '/initialisation':
      return <BootstrapReview />
    default:
      return <Home />
  }
}

function Home() {
  const [status, setStatus] = useState<ApiStatus>('checking')
  const [todo, setTodo] = useState<Todo | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    // Connecté : « À faire pour moi » ; sinon (401), l'accueil simple.
    fetchTodo(controller.signal)
      .then(setTodo)
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    fetchApiStatus(controller.signal).then((result) => {
      if (!controller.signal.aborted) setStatus(result)
    })
    return () => controller.abort()
  }, [])

  return (
    <main className="page">
      <h1>Jini</h1>
      <p className="subtitle">Outil interne de gestion de TaxiPay</p>
      <p className={`status status-${status}`} role="status" aria-live="polite">
        API :{' '}
        <strong data-testid="api-status" data-status={status}>
          {LABELS[status]}
        </strong>
      </p>
      {todo && <TodoList todo={todo} />}
      <a className="button" href="/account">
        Mon compte
      </a>
    </main>
  )
}
