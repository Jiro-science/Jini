import { useEffect, useState } from 'react'

import { ApiError, fetchMonthlyReport, NotSignedInError, type MonthlyReport } from '../api'
import Help from '../components/Help'

// Rapport mensuel (SPEC §6.C, §4.5) : dépenses approuvées (mois de rattachement) et recettes,
// par catégorie, sur douze mois. Provisoire tant que le mois est ouvert, définitif après sa
// clôture. Un associé voit les totaux et les catégories ; fondateurs, Président et finance voient
// aussi les pôles et les décisions du mois. Graphique SVG sans dépendance, palette du capital
// (--serie-1 dépenses, --serie-2 recettes) ; chaque valeur reste lisible dans les tableaux.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const SHORT = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 })
const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric' })
const TICK = new Intl.DateTimeFormat('fr-FR', { month: 'short' })
const DAY = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long' })

function xaf(value: string | number): string {
  return `${XAF.format(Number(value))} XAF`
}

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
      <h1>
        Rapport mensuel <Help section="rapport" />
      </h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Le rapport ne vous est pas ouvert.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && <Report report={state.report} onMonth={setMonth} />}
    </main>
  )
}

function Report({ report, onMonth }: { report: MonthlyReport; onMonth: (month: string) => void }) {
  const final = report.status === 'final'
  const balance = Number(report.revenues_xaf) - Number(report.expenses_xaf)
  return (
    <>
      <div className="actions" style={{ alignItems: 'center' }}>
        <label>
          Mois{' '}
          <input
            type="month"
            name="month"
            value={report.month.slice(0, 7)}
            onChange={(e) => e.target.value && onMonth(e.target.value)}
          />
        </label>
        <span className={final ? 'pill ok' : 'pill attente'} data-testid="report-status">
          {final ? 'Définitif' : `Provisoire, clôture le ${DAY.format(at(report.closes_on))}`}
        </span>
      </div>
      <h2>{MONTH.format(at(report.month))}</h2>
      <div className="stats" data-testid="report-totals">
        <div className="stat">
          <span>Dépenses approuvées</span>
          <strong>{xaf(report.expenses_xaf)}</strong>
        </div>
        <div className="stat">
          <span>Recettes</span>
          <strong>{xaf(report.revenues_xaf)}</strong>
        </div>
        <div className="stat">
          <span>Solde du mois</span>
          <strong>{xaf(balance)}</strong>
        </div>
      </div>
      <Chart series={report.series} />
      <Table title="Dépenses par catégorie" rows={report.expenses_by_category} />
      <Table title="Recettes par catégorie" rows={report.revenues_by_category} revenue />
      {report.detail && <Table title="Dépenses par pôle" rows={report.expenses_by_department} />}
      {report.decisions.length > 0 && (
        <>
          <h2>Décisions du mois</h2>
          <ul data-testid="report-decisions">
            {report.decisions.map((title, index) => (
              <li key={index}>{title}</li>
            ))}
          </ul>
        </>
      )}
    </>
  )
}

const REVENUE_LABELS: Record<string, string> = {
  sales: 'Ventes',
  funding_round: 'Levée de fonds',
  other: 'Autres',
}

function Table({
  title,
  rows,
  revenue = false,
}: {
  title: string
  rows: MonthlyReport['expenses_by_category']
  revenue?: boolean
}) {
  return (
    <>
      <h2>{title}</h2>
      {rows.length === 0 ? (
        <p>Rien ce mois-ci.</p>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <tbody>
              {rows.map((row) => (
                <tr key={row.label}>
                  <td>{revenue ? (REVENUE_LABELS[row.label] ?? row.label) : row.label}</td>
                  <td>{xaf(row.amount_xaf)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

const WIDTH = 640
const HEIGHT = 220
const LEFT = 48
const BOTTOM = 26

function Chart({ series }: { series: MonthlyReport['series'] }) {
  const max = Math.max(
    ...series.map((p) => Math.max(Number(p.expenses_xaf), Number(p.revenues_xaf))),
    1,
  )
  const slot = (WIDTH - LEFT) / series.length
  const bar = Math.max(Math.min(slot / 2 - 3, 18), 3)
  const scale = (value: string) => (Number(value) / max) * (HEIGHT - BOTTOM - 10)
  return (
    <figure className="charts">
      <figcaption>Dépenses et recettes sur douze mois (XAF)</figcaption>
      <p className="legend">
        <span className="swatch serie-1" /> Dépenses <span className="swatch serie-2" /> Recettes
      </p>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Dépenses et recettes sur douze mois"
        data-testid="report-chart"
      >
        <line x1={LEFT} x2={WIDTH} y1={HEIGHT - BOTTOM} y2={HEIGHT - BOTTOM} className="axis" />
        <text x={LEFT - 6} y={14} className="chart-label" textAnchor="end">
          {SHORT.format(max)}
        </text>
        {series.map((point, index) => {
          const x = LEFT + index * slot + slot / 2
          const spent = scale(point.expenses_xaf)
          const earned = scale(point.revenues_xaf)
          return (
            <g key={point.month} className="mark">
              <title>{`${MONTH.format(at(point.month))} : dépenses ${xaf(point.expenses_xaf)}, recettes ${xaf(point.revenues_xaf)}`}</title>
              <rect
                x={x - bar - 1}
                y={HEIGHT - BOTTOM - spent}
                width={bar}
                height={Math.max(spent, 0.5)}
                rx={3}
                className="serie-1"
              />
              <rect
                x={x + 1}
                y={HEIGHT - BOTTOM - earned}
                width={bar}
                height={Math.max(earned, 0.5)}
                rx={3}
                className="serie-2"
              />
              <text x={x} y={HEIGHT - 8} className="chart-label" textAnchor="middle">
                {TICK.format(at(point.month))}
              </text>
            </g>
          )
        })}
      </svg>
    </figure>
  )
}
