import { useEffect, useState } from 'react'

import { ApiError, fetchMonthlyReport, NotSignedInError, type MonthlyReport } from '../api'
import FlowChart from '../components/FlowChart'
import Help from '../components/Help'
import KeyFigure from '../components/KeyFigure'
import { formatXaf } from '../format'
import PageHeader from '../components/PageHeader'

// Rapport mensuel (SPEC §6.C, §4.5) : dépenses approuvées (mois de rattachement) et recettes,
// par catégorie, sur douze mois. Provisoire tant que le mois est ouvert, définitif après sa
// clôture. Un associé voit les totaux et les catégories ; fondateurs, Président et finance voient
// aussi les pôles et les décisions du mois.

const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric' })
const DAY = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long' })

function at(month: string): Date {
  return new Date(`${month.slice(0, 10)}T12:00:00`)
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; report: MonthlyReport }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function MonthlyReportPage() {
  const [month, setMonth] = useState<string | null>(null)
  const [state, setState] = useState<State>({ type: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    fetchMonthlyReport(month, controller.signal)
      .then((report) => setState({ type: 'ready', report }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [month])

  return (
    <main className="page">
      <PageHeader
        title="Rapport mensuel"
        help={<Help section="rapport" />}
        lead={state.type === 'ready' ? MONTH.format(at(state.report.month)) : undefined}
        action={
          state.type === 'ready' && (
            <div className="month-choice">
              <span
                className={state.report.status === 'final' ? 'pill ok' : 'pill attente'}
                data-testid="report-status"
              >
                {state.report.status === 'final'
                  ? 'Définitif'
                  : `Provisoire, clôture le ${DAY.format(at(state.report.closes_on))}`}
              </span>
              <input
                type="month"
                name="month"
                aria-label="Mois"
                value={state.report.month.slice(0, 7)}
                onChange={(e) => e.target.value && setMonth(e.target.value)}
              />
            </div>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Le rapport ne vous est pas ouvert.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && <Report report={state.report} />}
    </main>
  )
}

function Report({ report }: { report: MonthlyReport }) {
  const balance = Number(report.revenues_xaf) - Number(report.expenses_xaf)
  return (
    <>
      <div className="key-figures" data-testid="report-totals">
        <KeyFigure
          icon="income"
          tone="ok"
          label="Recettes"
          value={formatXaf(report.revenues_xaf)}
        />
        <KeyFigure
          icon="outcome"
          tone="info"
          label="Dépenses approuvées"
          value={formatXaf(report.expenses_xaf)}
        />
        <KeyFigure
          icon="finances"
          tone={balance < 0 ? 'ko' : 'attente'}
          label="Solde du mois"
          value={formatXaf(balance)}
        />
      </div>
      <section className="panel">
        <h2>Sur douze mois</h2>
        <FlowChart series={report.series} testId="report-chart" width={1000} />
      </section>
      <div className="breakdowns">
        <Breakdown title="Dépenses par catégorie" rows={report.expenses_by_category} />
        <Breakdown
          title="Recettes par catégorie"
          revenue
          rows={report.revenues_by_category.map((row) => ({
            ...row,
            label: REVENUE_LABELS[row.label] ?? row.label,
          }))}
        />
        {report.detail && (
          <Breakdown title="Dépenses par pôle" rows={report.expenses_by_department} />
        )}
        {report.decisions.length > 0 && (
          <section className="panel">
            <h2>Décisions du mois</h2>
            <ul data-testid="report-decisions">
              {report.decisions.map((title, index) => (
                <li key={index}>{title}</li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  )
}

const REVENUE_LABELS: Record<string, string> = {
  sales: 'Ventes',
  funding_round: 'Levée de fonds',
  other: 'Autres',
}

// Une barre par ligne, de la plus grande à la plus petite ; le montant est toujours écrit.
function Breakdown({
  title,
  rows,
  revenue = false,
}: {
  title: string
  rows: MonthlyReport['expenses_by_category']
  revenue?: boolean
}) {
  const sorted = [...rows].sort((a, b) => Number(b.amount_xaf) - Number(a.amount_xaf))
  const max = Math.max(...sorted.map((row) => Number(row.amount_xaf)), 1)
  return (
    <section className="panel">
      <h2>{title}</h2>
      {sorted.length === 0 ? (
        <p>Rien ce mois-ci.</p>
      ) : (
        <ul className={revenue ? 'bars revenue' : 'bars'}>
          {sorted.map((row) => (
            <li key={row.label}>
              <span>{row.label}</span>
              <strong>{formatXaf(row.amount_xaf)}</strong>
              <i
                aria-hidden="true"
                style={{ width: `${Math.max((Number(row.amount_xaf) / max) * 100, 0.5)}%` }}
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
