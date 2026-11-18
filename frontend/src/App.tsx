import { useEffect, useState } from 'react'

import { fetchAccount, fetchTodo, type Todo } from './api'
import { visibleEntries } from './menu'
import TodoList from './pages/Todo'
import Welcome from './components/Welcome'

import Account from './pages/Account'
import Assets from './pages/Assets'
import BootstrapReview from './pages/BootstrapReview'
import Budgets from './pages/Budgets'
import Capital from './pages/Capital'
import Commitments from './pages/Commitments'
import Decisions from './pages/Decisions'
import Departments from './pages/Departments'
import Dividends from './pages/Dividends'
import Directory from './pages/Directory'
import Expenses from './pages/Expenses'
import Files from './pages/Files'
import Guide from './pages/Guide'
import Loans from './pages/Loans'
import MonthlyReportPage from './pages/MonthlyReport'
import Objectives from './pages/Objectives'
import Programs from './pages/Programs'
import Revenues from './pages/Revenues'
import SettingsPage from './pages/Settings'
import Sheet from './pages/Sheet'
import SignIn from './pages/SignIn'
import Statutes from './pages/Statutes'
import Vault from './pages/Vault'
import Signatures from './pages/Signatures'
import ExternalSign from './pages/ExternalSign'
import Verify from './pages/Verify'
import Signup from './pages/Signup'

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
  const path = window.location.pathname
  return (
    <>
      {path !== '/sign-in' && <TopBar path={path} />}
      {path !== '/sign-in' && <Welcome />}
      <Page path={path} />
    </>
  )
}

// Barre du haut : la marque et les entrées permises (le serveur reste seul juge). Hors session,
// seule la marque s'affiche.
function TopBar({ path }: { path: string }) {
  const [permissions, setPermissions] = useState<readonly string[]>([])

  useEffect(() => {
    const controller = new AbortController()
    fetchAccount(controller.signal)
      .then((account) => setPermissions(account.permissions))
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  const seen = new Set<string>()
  const entries = visibleEntries(permissions).filter((entry) => {
    if (seen.has(entry.path)) return false
    seen.add(entry.path)
    return true
  })
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <a className="brand" href="/" aria-label="Jini, accueil">
          <img src="/taxipay-logo.png" alt="TaxiPay" width="55" height="32" />
          <span>Jini</span>
        </a>
        {entries.length > 0 && (
          <nav aria-label="Navigation">
            {entries.map((entry) => (
              <a
                key={entry.path}
                href={entry.path}
                data-testid={`nav-${entry.testId}`}
                aria-current={entry.path === path ? 'page' : undefined}
              >
                {entry.label}
              </a>
            ))}
          </nav>
        )}
      </div>
    </header>
  )
}

function Page({ path }: { path: string }) {
  // Lien personnel d'un signataire externe (sans compte).
  const external = /^\/signer\/([A-Za-z0-9_-]{20,64})$/.exec(path)
  if (external?.[1]) return <ExternalSign token={external[1]} />
  // Lien d'inscription d'une personne non listée (#19).
  const signup = /^\/inscription\/([A-Za-z0-9_-]{20,64})$/.exec(path)
  if (signup?.[1]) return <Signup token={signup[1]} />
  switch (path) {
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
    case '/statuts':
      return <Statutes />
    case '/dividendes':
      return <Dividends />
    case '/reglages':
      return <SettingsPage />
    case '/rapport-mensuel':
      return <MonthlyReportPage />
    case '/patrimoine':
      return <Assets />
    case '/objectifs':
      return <Objectives />
    case '/signatures':
      return <Signatures />
    case '/verifier':
      return <Verify />
    case '/coffre-fort':
      return <Vault />
    case '/guide':
      return <Guide />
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
