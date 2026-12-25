import { Suspense, useCallback, useEffect, useRef, useState, ViewTransition } from 'react'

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
import {
  Panel,
  Account,
  Assets,
  BootstrapReview,
  Budgets,
  Capital,
  Commitments,
  Decisions,
  Departments,
  Dividends,
  Directory,
  Expenses,
  Files,
  Home,
  Guide,
  Loans,
  Messaging,
  MonthlyReportPage,
  PayrollMassPage,
  Objectives,
  MyPayslips,
  Payroll,
  Programs,
  Revenues,
  SettingsPage,
  Sheet,
  SignIn,
  Signup,
  NotFound,
  Statutes,
  Templates,
  Vault,
  FactorResets,
  Partners,
  Signatures,
  ExternalSign,
  Verify,
  prepareUsual,
  readyCode,
} from './pages'
import { readPage, watchLinks } from './preload'
import Waiting from './components/Waiting'
import { enterAccount } from './session'
import Reconnect from './components/Reconnect'
import SessionEnd from './components/SessionEnd'

// Une page absente du serveur : Jini a été mis à jour, on repart de la nouvelle version.
window.addEventListener('vite:preloadError', () => window.location.reload())

// Aiguillage minimal sur le chemin (sans dépendance) : Caddy renvoie l'application pour toute
// route inconnue, la page est choisie ici.
export default function App() {
  const { path, search, turn } = useAddress(readPage)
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
        <ViewTransition key={`${path}${search} ${turn}`} default="none" enter="page" exit="page">
          <Page path={path} account={account} todo={todo} />
        </ViewTransition>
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
    const wait = window.setTimeout(prepareUsual, 1500)
    const stop = watchLinks(readyCode)
    return () => {
      window.clearTimeout(wait)
      stop()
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
