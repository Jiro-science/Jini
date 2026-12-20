import { useEffect, useState } from 'react'

import { ApiError, fetchMonthlyReport, NotSignedInError, type MonthlyReport } from '../api'
import Bars from '../components/Bars'
import FlowChart from '../components/FlowChart'
import Help from '../components/Help'
import KeyFigure from '../components/KeyFigure'
import { formatLongDay, formatXaf } from '../format'
import PageHeader from '../components/PageHeader'

// Rapport mensuel (SPEC §6.C, §4.5) : dépenses approuvées (mois de rattachement) et recettes,
// par catégorie, sur douze mois. Provisoire tant que le mois est ouvert, définitif après sa
// clôture. Un associé voit les totaux et les catégories ; fondateurs, Président et finance voient
// aussi les pôles et les décisions du mois.

const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric' })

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
                  : `Provisoire, clôture le ${formatLongDay(state.report.closes_on)}`}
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

/** Les mois d'avant la première écriture sont vides : ils n'apprennent rien, on les retire. */
function sinceStart(series: MonthlyReport['series']): MonthlyReport['series'] {
  const first = series.findIndex((p) => Number(p.revenues_xaf) > 0 || Number(p.expenses_xaf) > 0)
  return first <= 0 ? series : series.slice(Math.min(first, series.length - 2))
}

function Report({ report }: { report: MonthlyReport }) {
  const series = sinceStart(report.series)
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
        <h2>{series.length > 1 ? `Les ${series.length} derniers mois` : 'Ce mois-ci'}</h2>
        <FlowChart series={series} testId="report-chart" />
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
  sales: "Chiffre d'affaires",
  funding_round: 'Levée de fonds',
  other: 'Autres',
}

// De la plus grande à la plus petite ; chaque barre est la part du total du mois.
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
  const total = sorted.reduce((sum, row) => sum + Number(row.amount_xaf), 0)
  return (
    <section className="panel">
      <h2>{title}</h2>
      {sorted.length === 0 ? (
        <p>Rien ce mois-ci.</p>
      ) : (
        <Bars
          tone={revenue ? 'green' : 'blue'}
          rows={sorted.map((row) => {
            const part = total > 0 ? Number(row.amount_xaf) / total : 0
            const percent = part > 0 && part < 0.01 ? 'moins de 1' : Math.round(part * 100)
            return {
              key: row.label,
              label: row.label,
              value: `${formatXaf(row.amount_xaf)}${sorted.length > 1 ? `, ${percent} %` : ''}`,
              part,
            }
          })}
        />
      )}
    </section>
  )
}
