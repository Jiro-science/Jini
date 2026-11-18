import { useEffect, useState } from 'react'

import { fetchAccount, fetchTodo, type Account as AccountData, type Todo } from './api'
import Icon from './components/Icon'
import Shell from './components/Shell'
import { quickActions, visibleEntries } from './menu'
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
    <Shell path={path}>
      {path !== '/sign-in' && <Welcome />}
      <Page path={path} />
    </Shell>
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

const TODAY = new Intl.DateTimeFormat('fr-FR', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
  timeZone: 'Africa/Libreville',
})

function greeting(): string {
  const hour = Number(
    new Intl.DateTimeFormat('fr-FR', { hour: 'numeric', timeZone: 'Africa/Libreville' }).format(
      new Date(),
    ),
  )
  return hour < 18 ? 'Bonjour' : 'Bonsoir'
}

function Home() {
  const [status, setStatus] = useState<ApiStatus>('checking')
  const [todo, setTodo] = useState<Todo | null>(null)
  const [account, setAccount] = useState<AccountData | null>(null)
  const [now] = useState(() => ({ day: TODAY.format(new Date()), hello: greeting() }))

  useEffect(() => {
    const controller = new AbortController()
    // Connecté : « À faire pour moi » ; sinon (401), l'accueil simple.
    fetchTodo(controller.signal)
      .then(setTodo)
      .catch(() => undefined)
    fetchAccount(controller.signal)
      .then(setAccount)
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

  const apiStatus = (
    <p className={`status status-${status}`} role="status" aria-live="polite">
      <span className="status-dot" aria-hidden="true" />
      Service :{' '}
      <strong data-testid="api-status" data-status={status}>
        {LABELS[status]}
      </strong>
    </p>
  )

  // Connecté dès que les tâches ou le compte répondent (sinon, l'accueil simple).
  if (!account && !todo) {
    return (
      <main className="page landing">
        <h1>Jini</h1>
        <p className="subtitle">L’outil interne de gestion de TaxiPay</p>
        <a className="button" href="/sign-in">
          Se connecter
        </a>
        {apiStatus}
      </main>
    )
  }

  const permissions = account?.permissions ?? []
  const entries = visibleEntries(permissions)
  const actions = quickActions(permissions)
  const shares = todo?.dashboard
  const percent =
    shares && shares.total_shares > 0 && shares.my_shares > 0
      ? (shares.my_shares * 100) / shares.total_shares
      : null
  return (
    <main className="page home">
      <section className="hero-card">
        <div>
          <p className="eyebrow">{now.day}</p>
          <h1>
            {now.hello}
            {account?.given_name ? ` ${account.given_name}` : ''}
          </h1>
          <p className="subtitle">
            {todo && todo.tasks.length > 0
              ? `${todo.tasks.length} ${todo.tasks.length > 1 ? 'choses vous attendent' : 'chose vous attend'} aujourd’hui.`
              : 'Tout est à jour. Bonne journée !'}
          </p>
        </div>
        {actions.length > 0 && (
          <div className="hero-actions">
            {actions.slice(0, 3).map((a) => (
              <a key={a.label} href={a.path} className="button secondary">
                <Icon name={a.icon} size={18} />
                {a.label}
              </a>
            ))}
          </div>
        )}
      </section>

      <div className="home-grid">
        <section className="card home-todo">
          {todo ? <TodoList todo={todo} /> : <p>Chargement…</p>}
        </section>
        {percent !== null && shares && (
          <section className="card stat-card">
            <p className="eyebrow">Ma part du capital</p>
            <p className="big-number">
              {percent.toFixed(2).replace('.', ',')} <small>%</small>
            </p>
            <div className="meter-track" aria-hidden="true">
              <span className="meter-value" style={{ width: `${Math.min(100, percent)}%` }} />
            </div>
            <p className="muted">
              {new Intl.NumberFormat('fr-FR').format(shares.my_shares)} actions sur{' '}
              {new Intl.NumberFormat('fr-FR').format(shares.total_shares)}
            </p>
            <a href="/capital">Voir le capital →</a>
          </section>
        )}
      </div>

      <section>
        <h2 className="section-title">Accès rapide</h2>
        <div className="tiles">
          {entries
            .filter((e) => e.group !== 'Aide et compte')
            .map((e) => (
              <a key={e.path} href={e.path} className="tile">
                <span className="tile-icon">
                  <Icon name={e.icon} />
                </span>
                <span>
                  <strong>{e.label}</strong>
                  <small>{e.group}</small>
                </span>
              </a>
            ))}
        </div>
      </section>
      <footer className="home-foot">{apiStatus}</footer>
    </main>
  )
}
