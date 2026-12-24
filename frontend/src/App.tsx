import { lazy, Suspense, useCallback, useEffect, useRef, useState, type ComponentType } from 'react'

import {
  CHANGE_EVENT,
  fetchAccount,
  fetchTodo,
  NotSignedInError,
  type Account as AccountData,
  type Todo,
} from './api'
import Shell from './components/Shell'
import Welcome from './components/Welcome'
import { fetchUnread } from './messaging/api'
import { onRecount } from './messaging/unread'
import { claimDevice } from './messaging/device'
import { FULL_PATH, usePanel, WINDOW_PATH } from './messaging/display'
import { useLive, useReread } from './messaging/live'
import { useAddress } from './navigation'
import Waiting from './components/Waiting'
import { enterAccount } from './session'
import Reconnect from './components/Reconnect'
import SessionEnd from './components/SessionEnd'

// Chaque page arrive à part ; celles du menu se préparent dès que la première est affichée.
const pending: (() => Promise<unknown>)[] = []
function page<P>(load: () => Promise<{ default: ComponentType<P> }>) {
  pending.push(load)
  return lazy(load)
}
const Panel = page(() => import('./messaging/Panel'))
const Account = page(() => import('./pages/Account'))
const Assets = page(() => import('./pages/Assets'))
const BootstrapReview = page(() => import('./pages/BootstrapReview'))
const Budgets = page(() => import('./pages/Budgets'))
const Capital = page(() => import('./pages/Capital'))
const Commitments = page(() => import('./pages/Commitments'))
const Decisions = page(() => import('./pages/Decisions'))
const Departments = page(() => import('./pages/Departments'))
const Dividends = page(() => import('./pages/Dividends'))
const Directory = page(() => import('./pages/Directory'))
const Expenses = page(() => import('./pages/Expenses'))
const Files = page(() => import('./pages/Files'))
const Home = page(() => import('./pages/Home'))
const Guide = page(() => import('./pages/Guide'))
const Loans = page(() => import('./pages/Loans'))
const Messaging = page(() => import('./pages/Messaging'))
const MonthlyReportPage = page(() => import('./pages/MonthlyReport'))
const PayrollMassPage = page(() => import('./pages/PayrollMass'))
const Objectives = page(() => import('./pages/Objectives'))
const MyPayslips = page(() => import('./pages/MyPayslips'))
const Payroll = page(() => import('./pages/Payroll'))
const Programs = page(() => import('./pages/Programs'))
const Revenues = page(() => import('./pages/Revenues'))
const SettingsPage = page(() => import('./pages/Settings'))
const Sheet = page(() => import('./pages/Sheet'))
const SignIn = page(() => import('./pages/SignIn'))
const Signup = page(() => import('./pages/Signup'))
const NotFound = page(() => import('./pages/NotFound'))
const Statutes = page(() => import('./pages/Statutes'))
const Templates = page(() => import('./pages/Templates'))
const Vault = page(() => import('./pages/Vault'))
const FactorResets = page(() => import('./pages/FactorResets'))
const Partners = page(() => import('./pages/Partners'))
const Signatures = page(() => import('./pages/Signatures'))
const ExternalSign = page(() => import('./pages/ExternalSign'))
const Verify = page(() => import('./pages/Verify'))

// Une page absente du serveur : Jini a été mis à jour, on repart de la nouvelle version.
window.addEventListener('vite:preloadError', () => window.location.reload())

function prepare() {
  const next = pending.shift()
  if (next) void next().then(prepare, () => undefined)
}

// Aiguillage minimal sur le chemin (sans dépendance) : Caddy renvoie l'application pour toute
// route inconnue, la page est choisie ici.
export default function App() {
  const { path, search, turn } = useAddress()
  const { account, todo } = useSession(turn)
  const unreadCount = useUnread(account)
  const panel = usePanel(path)
  if (path === '/sign-in' || EXTERNAL_PATH.test(path) || SIGNUP_PATH.test(path))
    return (
      <Shell path={path} account={null} todo={null} expenseCount={0} unreadCount={0}>
        <Suspense fallback={<Pending />}>
          <Page path={path} account={null} todo={null} />
        </Suspense>
      </Shell>
    )
  if (path === WINDOW_PATH)
    return (
      <Suspense fallback={<Pending />}>
        <Messaging account={account} display="window" />
      </Suspense>
    )
  return (
    <Shell
      path={path}
      account={account}
      rail={path === FULL_PATH}
      onMessaging={panel.show}
      aside={
        panel.shown &&
        account?.permissions.includes('messaging.use') && (
          <Suspense fallback={null}>
            <Panel key={panel.turn} account={account} onClose={panel.close} />
          </Suspense>
        )
      }
      todo={todo ?? null}
      expenseCount={todo?.tasks.filter((t) => t.kind.startsWith('expense_')).length ?? 0}
      unreadCount={unreadCount}
    >
      <Welcome />
      <Reconnect />
      {account && <SessionEnd />}
      <Suspense fallback={<Pending />}>
        <Page key={`${path}${search} ${turn}`} path={path} account={account} todo={todo} />
      </Suspense>
    </Shell>
  )
}

function Pending() {
  return (
    <main className="page">
      <Waiting title />
    </main>
  )
}

// Lien personnel d'un signataire externe (sans compte).
const EXTERNAL_PATH = /^\/signer\/([A-Za-z0-9_-]{20,64})$/

// Lien d'inscription, à usage unique.
const SIGNUP_PATH = /^\/inscription\/([A-Za-z0-9_-]{20,64})$/

// Les droits (menu) et les tâches (accueil, compteur du menu) de la personne connectée. Les
// tâches sont relues après chaque action enregistrée, pour que le compteur reste juste.
function useSession(turn: number): {
  account: AccountData | null | undefined
  todo: Todo | null | undefined
} {
  const [account, setAccount] = useState<AccountData | null>()
  // `undefined` : pas encore lue ; `null` : ne répond pas.
  const [todo, setTodo] = useState<Todo | null>()

  // Relu à chaque page : un droit donné ou retiré, une session finie se voient tout de suite.
  useEffect(() => {
    const controller = new AbortController()
    const loadTodo = () => {
      fetchTodo(controller.signal)
        .then(setTodo)
        .catch(() => {
          if (!controller.signal.aborted) setTodo((known) => known ?? null)
        })
    }
    fetchAccount(controller.signal)
      .then((found) => {
        enterAccount(found.user_id)
        setAccount(found)
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        // Coupure de réseau : ce qui est affiché reste, la page dira ce qui ne répond pas.
        setAccount((known) => (error instanceof NotSignedInError ? null : (known ?? null)))
      })
    loadTodo()
    window.addEventListener(CHANGE_EVENT, loadTodo)
    return () => {
      controller.abort()
      window.removeEventListener(CHANGE_EVENT, loadTodo)
    }
  }, [turn])

  useEffect(() => {
    // Après la première page, sans la ralentir.
    const wait = window.setTimeout(prepare, 1500)
    return () => window.clearTimeout(wait)
  }, [])

  return { account, todo }
}

// Conversations à lire, pour le menu : relues à chaque nouveauté, sur toutes les pages.
function useUnread(account: AccountData | null | undefined): number {
  const [count, setCount] = useState(0)
  const userId = account?.permissions.includes('messaging.use') ? account.user_id : null
  const connectedAt = account?.connected_at
  const wait = useRef<number | undefined>(undefined)
  const keepUp = useReread(() => fetchUnread().then(({ conversations }) => setCount(conversations)))
  const load = useCallback(() => {
    window.clearTimeout(wait.current)
    wait.current = window.setTimeout(keepUp, 300)
  }, [keepUp])
  useEffect(() => {
    if (!userId || !connectedAt) return
    load()
    claimDevice(userId, connectedAt).catch(() => undefined)
  }, [userId, connectedAt, load])
  useLive(userId !== null, (event) => {
    if (event.kind !== 'presence' && event.kind !== 'typing') load()
  })
  useEffect(() => (userId ? onRecount(load) : undefined), [userId, load])
  return count
}

function Page({
  path,
  account,
  todo,
}: {
  path: string
  account: AccountData | null | undefined
  todo: Todo | null | undefined
}) {
  const external = EXTERNAL_PATH.exec(path)
  if (external?.[1]) return <ExternalSign token={external[1]} />
  const signup = SIGNUP_PATH.exec(path)
  if (signup?.[1]) return <Signup token={signup[1]} />
  switch (path) {
    case '/account':
      return <Account />
    case '/sign-in':
      return <SignIn />
    case '/directory':
      return <Directory />
    case '/departments':
      return (
        <Departments canManage={account?.permissions.includes('departments.manage') ?? false} />
      )
    case '/messagerie':
      return <Messaging account={account} />
    case '/capital':
      return <Capital />
    case '/capital/registre':
      return <Capital part="register" />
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
    case '/masse-salariale':
      return <PayrollMassPage />
    case '/rapport-mensuel':
      return <MonthlyReportPage />
    case '/patrimoine':
      return <Assets />
    case '/objectifs':
      return <Objectives />
    case '/signatures':
      return <Signatures />
    case '/modeles':
      return <Templates />
    case '/paie':
      return <Payroll />
    case '/fiches-de-paie':
      return <MyPayslips />
    case '/verifier':
      return <Verify />
    case '/coffre-fort':
      return <Vault />
    case '/partenaires':
      return <Partners />
    case '/reinitialisations':
      return <FactorResets />
    case '/guide':
      return <Guide />
    case '/initialisation':
      return <BootstrapReview />
    case '/':
      return <Home account={account} todo={todo} />
    default:
      return <NotFound />
  }
}
