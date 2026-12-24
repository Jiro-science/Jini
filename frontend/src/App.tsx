import { useCallback, useEffect, useRef, useState } from 'react'

import {
  CHANGE_EVENT,
  fetchAccount,
  fetchTodo,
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
import Panel from './messaging/Panel'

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
import Home from './pages/Home'
import Guide from './pages/Guide'
import Loans from './pages/Loans'
import Messaging from './pages/Messaging'
import MonthlyReportPage from './pages/MonthlyReport'
import PayrollMassPage from './pages/PayrollMass'
import Objectives from './pages/Objectives'
import MyPayslips from './pages/MyPayslips'
import Payroll from './pages/Payroll'
import Programs from './pages/Programs'
import Revenues from './pages/Revenues'
import SettingsPage from './pages/Settings'
import Sheet from './pages/Sheet'
import SignIn from './pages/SignIn'
import Signup from './pages/Signup'
import NotFound from './pages/NotFound'
import Reconnect from './components/Reconnect'
import Statutes from './pages/Statutes'
import Templates from './pages/Templates'
import Vault from './pages/Vault'
import FactorResets from './pages/FactorResets'
import Partners from './pages/Partners'
import Signatures from './pages/Signatures'
import ExternalSign from './pages/ExternalSign'
import Verify from './pages/Verify'

// Aiguillage minimal sur le chemin (sans dépendance) : Caddy renvoie l'application pour toute
// route inconnue, la page est choisie ici.
export default function App() {
  const path = window.location.pathname
  const { account, todo } = useSession()
  const unreadCount = useUnread(account)
  const panel = usePanel(path)
  if (path === '/sign-in' || EXTERNAL_PATH.test(path) || SIGNUP_PATH.test(path))
    return (
      <Shell path={path} account={null} taskCount={0} expenseCount={0} unreadCount={0}>
        <Page path={path} account={null} todo={null} />
      </Shell>
    )
  if (path === WINDOW_PATH) return <Messaging account={account} display="window" />
  return (
    <Shell
      path={path}
      account={account}
      rail={path === FULL_PATH}
      onMessaging={panel.show}
      aside={
        panel.shown &&
        account?.permissions.includes('messaging.use') && (
          <Panel key={panel.turn} account={account} onClose={panel.close} />
        )
      }
      taskCount={todo?.tasks.length ?? 0}
      expenseCount={todo?.tasks.filter((t) => t.kind.startsWith('expense_')).length ?? 0}
      unreadCount={unreadCount}
    >
      <Welcome />
      <Reconnect />
      <Page path={path} account={account} todo={todo} />
    </Shell>
  )
}

// Lien personnel d'un signataire externe (sans compte).
const EXTERNAL_PATH = /^\/signer\/([A-Za-z0-9_-]{20,64})$/

// Lien d'inscription, à usage unique.
const SIGNUP_PATH = /^\/inscription\/([A-Za-z0-9_-]{20,64})$/

// Les droits (menu) et les tâches (accueil, compteur du menu) de la personne connectée. Les
// tâches sont relues après chaque action enregistrée, pour que le compteur reste juste.
function useSession(): { account: AccountData | null | undefined; todo: Todo | null } {
  const [account, setAccount] = useState<AccountData | null>()
  const [todo, setTodo] = useState<Todo | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    const loadTodo = () => {
      fetchTodo(controller.signal)
        .then(setTodo)
        .catch(() => undefined)
    }
    fetchAccount(controller.signal)
      .then(setAccount)
      .catch(() => {
        if (!controller.signal.aborted) setAccount(null)
      })
    loadTodo()
    window.addEventListener(CHANGE_EVENT, loadTodo)
    return () => {
      controller.abort()
      window.removeEventListener(CHANGE_EVENT, loadTodo)
    }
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
  todo: Todo | null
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
