import { useEffect, useState, type ReactNode } from 'react'

import {
  ApiError,
  fetchClosedReport,
  fetchMonthlyReport,
  NotSignedInError,
  type ClosedReport,
  type MonthlyReport,
} from '../api'
import Bars from '../components/Bars'
import DayLine from '../components/DayLine'
import FlowChart from '../components/FlowChart'
import Help from '../components/Help'
import KeyFigure from '../components/KeyFigure'
import PageHeader from '../components/PageHeader'
import { PeriodChoice } from '../components/Period'
import { Facts } from '../components/Totals'
import { formatDay, formatMonth, formatXaf, isoToday, monthAfter, monthName, of } from '../format'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Rapport mensuel (SPEC §6.C, §4.5) : dépenses approuvées (mois de rattachement) et recettes, par
// catégorie. Un seul mois : provisoire tant qu'il est ouvert, définitif après sa clôture. Tous les
// mois : ceux qui sont clôturés. Un associé voit les totaux et les catégories ; fondateurs,
// Président et finance voient aussi les pôles, le jour par jour et les décisions du mois.

type State =
  | { type: 'loading' }
  | { type: 'month'; report: MonthlyReport }
  | { type: 'closed'; report: ClosedReport }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

/** « mai » et « novembre 2026 », ou « novembre 2025 » si l'année change. */
function between(first: string, last: string): string {
  const same = first.slice(0, 4) === last.slice(0, 4)
  const start = same ? monthName(first) : formatMonth(first).toLowerCase()
  const end = formatMonth(last).toLowerCase()
  if (first === last) return end
  return `${/^[ao]/.test(start) ? "d'" : 'de '}${start} à ${end}`
}

export default function MonthlyReportPage() {
  const current = isoToday().slice(0, 7)
  // Au départ, le mois écoulé, comme l'avis du 1er du mois.
  const [month, setMonth] = useState<string | null>(monthAfter(current, -1))
  const [state, setState] = useState<State>({ type: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    const load = (): Promise<State> =>
      month
        ? fetchMonthlyReport(month, controller.signal).then((report) => ({ type: 'month', report }))
        : fetchClosedReport(controller.signal).then((report) => ({ type: 'closed', report }))
    show(load, setState).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
      else setState({ type: 'error' })
    })
    return () => controller.abort()
  }, [month])

  const series = state.type === 'closed' ? state.report.series.map((p) => p.month.slice(0, 7)) : []
  const [first] = series
  const last = series.at(-1)
  return (
    <main className="page">
      <PageHeader
        title="Rapport mensuel"
        help={<Help section="rapport" />}
        lead={
          state.type === 'month'
            ? formatMonth(state.report.month.slice(0, 7))
            : first && last
              ? `Les mois clôturés, ${between(first, last)}`
              : undefined
        }
        action={
          state.type === 'month' && (
            <span
              className={state.report.status === 'final' ? 'pill ok' : 'pill attente'}
              data-testid="report-status"
            >
              {state.report.status === 'final'
                ? 'Définitif'
                : `Provisoire, clôture le ${formatDay(state.report.closes_on)}`}
            </span>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Le rapport ne vous est pas ouvert.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {(state.type === 'month' || state.type === 'closed') && (
        <PeriodChoice
          month={month}
          onChange={setMonth}
          start={monthAfter(current, -1)}
          max={current}
          testId="report-period"
        />
      )}
      {state.type === 'month' && <OneReport report={state.report} />}
      {state.type === 'closed' && <Closed report={state.report} />}
    </main>
  )
}

function Totals({ report, months }: { report: ClosedReport; months?: number }) {
  const balance = Number(report.revenues_xaf) - Number(report.expenses_xaf)
  const over = months ? `, ${months} mois` : ''
  return (
    <div className="key-figures" data-testid="report-totals">
      <KeyFigure
        icon="income"
        tone="ok"
        label={`Recettes${over}`}
        value={formatXaf(report.revenues_xaf)}
      />
      <KeyFigure
        icon="outcome"
        tone="info"
        label={`Dépenses approuvées${over}`}
        value={formatXaf(report.expenses_xaf)}
      />
      <KeyFigure
        icon="finances"
        tone={balance < 0 ? 'ko' : 'attente'}
        label={months ? 'Solde cumulé' : 'Solde du mois'}
        value={formatXaf(balance)}
      />
    </div>
  )
}

function OneReport({ report }: { report: MonthlyReport }) {
  const month = report.month.slice(0, 7)
  return (
    <>
      <Totals report={report} />
      {report.detail && (
        <section className="panel">
          <h2>{`${formatMonth(month)}, jour par jour`}</h2>
          <p className="discreet">
            Le total cumulé des recettes et des dépenses depuis le 1er {monthName(month)}. Une
            recette se saisit pour le mois entier : elle compte dès le 1er.
          </p>
          <DayLine
            month={month}
            label={`Recettes et dépenses cumulées ${of(monthName(month))}`}
            cumulative
            series={[
              {
                label: 'Recettes',
                tone: 'income',
                rows: [{ day: `${month}-01`, amount: Number(report.revenues_xaf) }],
              },
              {
                label: 'Dépenses',
                tone: 'spending',
                rows: report.days.map((d) => ({ day: d.day, amount: Number(d.expenses_xaf) })),
              },
            ]}
            testId="report-days"
          />
        </section>
      )}
      <Breakdowns report={report}>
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
      </Breakdowns>
    </>
  )
}

function Closed({ report }: { report: ClosedReport }) {
  const months = report.series.map((p) => ({
    month: p.month.slice(0, 7),
    spent: Number(p.expenses_xaf),
    balance: Number(p.revenues_xaf) - Number(p.expenses_xaf),
  }))
  const [first] = months
  if (!first) return <p data-testid="report-none">Aucun mois clôturé pour le moment.</p>
  const best = months.reduce((a, b) => (b.balance > a.balance ? b : a), first)
  const heaviest = months.reduce((a, b) => (b.spent > a.spent ? b : a), first)
  const average = months.reduce((sum, m) => sum + m.balance, 0) / months.length
  return (
    <>
      <Totals report={report} months={months.length} />
      <Facts
        testId="report-highlights"
        facts={[
          {
            label: 'Meilleur mois',
            value: formatMonth(best.month),
            note: `solde de ${formatXaf(best.balance)}`,
          },
          {
            label: 'Mois le plus dépensier',
            value: formatMonth(heaviest.month),
            note: `${formatXaf(heaviest.spent)} de dépenses`,
          },
          {
            label: 'Solde moyen par mois',
            value: formatXaf(average),
            note:
              months.length === 1 ? 'sur le seul mois clôturé' : `sur les ${months.length} mois`,
          },
        ]}
      />
      <section className="panel">
        <h2>Recettes et dépenses, mois par mois</h2>
        {/* Trois ans au plus : au-delà, la courbe ne se lit plus. */}
        <FlowChart series={report.series.slice(-36)} testId="report-chart" />
      </section>
      <Breakdowns report={report} />
    </>
  )
}

function Breakdowns({ report, children }: { report: ClosedReport; children?: ReactNode }) {
  return (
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
      {children}
    </div>
  )
}

const REVENUE_LABELS: Record<string, string> = {
  sales: "Chiffre d'affaires",
  funding_round: 'Levée de fonds',
  other: 'Autres',
}

// De la plus grande à la plus petite ; chaque barre est la part du total.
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
        <p>Rien sur la période.</p>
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
