import { useEffect, useState } from 'react'

import {
  fetchExpenses,
  fetchMonthlyReport,
  type Account,
  type ExpenseItem,
  type MonthlyReport,
  type Todo,
} from '../api'
import ExpenseStatus from '../components/ExpenseStatus'
import FlowChart from '../components/FlowChart'
import Gate from '../components/Gate'
import KeyFigure from '../components/KeyFigure'
import PageHeader from '../components/PageHeader'
import Waiting from '../components/Waiting'
import { Variation } from '../components/Totals'
import { formatDay, formatXaf, latestFirst } from '../format'
import TodoList from './Todo'
import { show } from '../memory'
import { go } from '../navigation'

// Accueil (SPEC §4.8) : d'abord ce qui attend la personne, puis un tableau de bord court, limité
// à ce que ses droits ouvrent. Hors session, une simple porte d'entrée.

type ApiStatus = 'checking' | 'up' | 'down'

const API_LABELS: Record<ApiStatus, string> = {
  checking: 'Vérification du service…',
  up: 'Service opérationnel',
  down: 'Service indisponible',
}

const TODAY = new Intl.DateTimeFormat('fr-FR', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
  year: 'numeric',
})
const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long' })
const NUMBER = new Intl.NumberFormat('fr-FR')
const RECENT = 5
const MONTHS = 6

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

export default function Home({
  account,
  todo,
}: {
  account: Account | null | undefined
  todo: Todo | null | undefined
}) {
  if (todo) return <Dashboard account={account} todo={todo} />
  if (account)
    return (
      <main className="page" data-testid="home">
        <h1>Accueil</h1>
        {todo === undefined && <Waiting />}
        <ApiState />
      </main>
    )
  return (
    <Gate title="Jini" lead="L'outil de gestion interne de TaxiPay.">
      {account === null && (
        <a className="button" href="/api/auth/login">
          Se connecter
        </a>
      )}
      <ApiState />
    </Gate>
  )
}

function waiting(count: number): string {
  if (count === 0) return "Rien n'attend votre réponse."
  return count === 1
    ? 'Une chose attend votre réponse.'
    : `${count} choses attendent votre réponse.`
}

function capitalized(text: string): string {
  return text.slice(0, 1).toLocaleUpperCase('fr') + text.slice(1)
}

function Dashboard({ account, todo }: { account: Account | null | undefined; todo: Todo }) {
  const { my_shares, total_shares } = todo.dashboard
  const [today] = useState(() => new Date())
  const can = (permission: string) => account?.permissions.includes(permission) ?? false
  const report = useReport(can('monthly_report.read'), today)
  const expenses = useExpenses(can('expenses.read'))
  const name = account?.given_name
  return (
    <main className="page" data-testid="home">
      <PageHeader
        banner
        title={name ? `Bonjour, ${name}` : 'Bonjour'}
        lead={`${capitalized(TODAY.format(today))}. ${waiting(todo.tasks.length)}`}
        action={
          can('expenses.submit') && (
            <a className="button" href="/expenses#nouvelle">
              Nouvelle dépense
            </a>
          )
        }
      />
      {account?.passkey_required && (
        <p className="notice" role="status" data-testid="home-passkey">
          Votre rôle demande une passkey pour vous connecter.{' '}
          <a href="/account">Ajoutez-la dans « Mon compte »</a>.
        </p>
      )}
      {/* D'un seul coup : un bloc arrivé en retard ferait sauter ce qu'on est en train de lire. */}
      {report === undefined || expenses === undefined ? (
        <Waiting />
      ) : (
        <>
          <Figures report={report} expenses={expenses} />
          <div className="columns">
            <section className="panel">
              <h2>À faire pour moi</h2>
              <TodoList todo={todo} />
            </section>
            {report && report.series.length > 1 && (
              <section className="panel">
                <div className="section-head">
                  <h2>Recettes et dépenses</h2>
                  <a href="/rapport-mensuel">Détail</a>
                </div>
                <FlowChart series={report.series.slice(-MONTHS)} />
              </section>
            )}
          </div>
          <div className="columns wide-left">
            {expenses && expenses.length > 0 && <RecentExpenses expenses={expenses} />}
            {total_shares > 0 && (
              <section className="panel share">
                <h2>{my_shares > 0 ? 'Votre part du capital' : 'Capital'}</h2>
                <Shares mine={my_shares} total={total_shares} />
                <a href="/capital">Voir la répartition</a>
              </section>
            )}
          </div>
          <ApiState />
        </>
      )}
    </main>
  )
}

// En cas d'échec, les chiffres ne s'affichent pas : la page concernée dira pourquoi.
// `undefined` : pas encore lu.
function useReport(allowed: boolean, today: Date): MonthlyReport | null | undefined {
  const [report, setReport] = useState<MonthlyReport | null>()
  useEffect(() => {
    if (!allowed) return
    const controller = new AbortController()
    const month = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}`
    show(() => fetchMonthlyReport(month, controller.signal), setReport).catch(
      () => controller.signal.aborted || setReport(null),
    )
    return () => controller.abort()
  }, [allowed, today])
  return allowed ? report : null
}

function useExpenses(allowed: boolean): ExpenseItem[] | null | undefined {
  const [expenses, setExpenses] = useState<ExpenseItem[] | null>()
  useEffect(() => {
    if (!allowed) return
    const controller = new AbortController()
    show(
      () => fetchExpenses(controller.signal),
      (view) => setExpenses(view.expenses),
    ).catch(() => controller.signal.aborted || setExpenses(null))
    return () => controller.abort()
  }, [allowed])
  return allowed ? expenses : null
}

function total(expenses: ExpenseItem[]): string {
  return formatXaf(expenses.reduce((sum, e) => sum + Number(e.amount_xaf), 0))
}

function Figures({
  report,
  expenses,
}: {
  report: MonthlyReport | null
  expenses: ExpenseItem[] | null
}) {
  if (!report && !expenses) return null
  const series = report?.series.slice(-MONTHS) ?? []
  const before = series.at(-2)
  const month = report ? MONTH.format(new Date(`${report.month.slice(0, 10)}T12:00:00`)) : ''
  const toDecide = expenses?.filter((e) => e.can_decide) ?? []
  const late = expenses?.filter((e) => e.payment_status === 'overdue') ?? []
  return (
    <div className="key-figures" data-testid="home-figures">
      {report && (
        <>
          <KeyFigure
            icon="income"
            tone="ok"
            label={`Recettes, ${month}`}
            value={formatXaf(report.revenues_xaf)}
            note={
              before && (
                <Variation
                  now={Number(report.revenues_xaf)}
                  before={Number(before.revenues_xaf)}
                  month={before.month.slice(0, 7)}
                  income
                  testId="home-variation"
                />
              )
            }
            trend={series.map((p) => Number(p.revenues_xaf))}
          />
          <KeyFigure
            icon="outcome"
            tone="info"
            label={`Dépenses, ${month}`}
            value={formatXaf(report.expenses_xaf)}
            note={
              before && (
                <Variation
                  now={Number(report.expenses_xaf)}
                  before={Number(before.expenses_xaf)}
                  month={before.month.slice(0, 7)}
                  testId="home-variation"
                />
              )
            }
            trend={series.map((p) => Number(p.expenses_xaf))}
          />
        </>
      )}
      {toDecide.length > 0 && (
        <KeyFigure
          icon="clock"
          tone="attente"
          label="Dépenses à valider"
          onOpen={() => go('/expenses#decide')}
          value={String(toDecide.length)}
          note={total(toDecide)}
        />
      )}
      {late.length > 0 && (
        <KeyFigure
          icon="alert"
          tone="ko"
          label={late.length === 1 ? 'Paiement en retard' : 'Paiements en retard'}
          value={String(late.length)}
          note={total(late)}
          testId="home-late"
          onOpen={() => go('/expenses#late')}
        />
      )}
    </div>
  )
}

const RADIUS = 50
const TURN = 2 * Math.PI * RADIUS

function Shares({ mine, total }: { mine: number; total: number }) {
  if (mine === 0)
    return <p data-testid="dashboard-shares">{NUMBER.format(total)} actions effectives.</p>
  const percent = (mine * 100) / total
  return (
    <div className="share-figure" data-testid="dashboard-shares">
      <svg viewBox="0 0 124 124" aria-hidden="true">
        <circle className="share-all" cx="62" cy="62" r={RADIUS} />
        <circle
          className="share-mine"
          cx="62"
          cy="62"
          r={RADIUS}
          strokeDasharray={`${(percent / 100) * TURN} ${TURN}`}
          transform="rotate(-90 62 62)"
        />
      </svg>
      <p>
        <strong>{percent.toFixed(2).replace('.', ',')} %</strong>
        {NUMBER.format(mine)} actions sur {NUMBER.format(total)}
      </p>
    </div>
  )
}

function RecentExpenses({ expenses }: { expenses: ExpenseItem[] }) {
  return (
    <section className="panel">
      <div className="section-head">
        <h2>Dernières dépenses</h2>
        <a href="/expenses">Tout voir</a>
      </div>
      <ul className="rows" data-testid="home-expenses">
        {latestFirst(expenses)
          .slice(0, RECENT)
          .map((e) => (
            <li key={e.id} className="home-expense">
              <div>
                <span className="row-title">{e.description}</span>
                <small>
                  {e.mine ? 'Vous' : e.author}, {formatDay(e.spent_on)}
                </small>
              </div>
              <ExpenseStatus expense={e} />
              <span className="amount">{formatXaf(e.amount_xaf)}</span>
            </li>
          ))}
      </ul>
    </section>
  )
}

function ApiState() {
  const [status, setStatus] = useState<ApiStatus>('checking')

  useEffect(() => {
    const controller = new AbortController()
    fetchApiStatus(controller.signal).then((result) => {
      if (!controller.signal.aborted) setStatus(result)
    })
    return () => controller.abort()
  }, [])

  return (
    <p className={`status status-${status}`} role="status" aria-live="polite">
      <span data-testid="api-status" data-status={status}>
        {API_LABELS[status]}
      </span>
    </p>
  )
}
