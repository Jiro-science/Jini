import type { ReactNode } from 'react'

import { formatMonth, formatXaf, isoToday, monthAfter, monthName, of } from '../format'
import { monthsOf, totalOf, type Amount } from '../months'

const PERCENT = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })

/** « ▼ 19 % par rapport à novembre ». `income` : une hausse des recettes est bonne (vert) ; pour
 * une dépense, c'est l'inverse. Rien si le mois d'avant est vide. */
export function Variation({
  now,
  before,
  month,
  income = false,
  short = false,
  testId,
}: {
  now: number
  before: number
  /** Le mois comparé (« 2026-11 »). */
  month: string
  income?: boolean
  short?: boolean
  testId?: string
}) {
  if (before <= 0) return short ? <span className="discreet">Rien à comparer</span> : null
  const change = Math.round(((now - before) / before) * 100)
  const tone = change === 0 ? '' : change > 0 === income ? 'ok' : 'ko'
  return (
    <span className={`variation ${tone}`} data-testid={testId}>
      {change > 0 ? '▲' : change < 0 ? '▼' : '='} {PERCENT.format(Math.abs(change))} %
      {!short && ` par rapport à ${monthName(month)}`}
    </span>
  )
}

export type Fact = { label: string; value: ReactNode; note?: string }

/** Trois chiffres clés côte à côte ; sur téléphone, deux puis le troisième sur toute la largeur. */
export function Facts({ facts, testId }: { facts: Fact[]; testId?: string }) {
  return (
    <dl className="facts" data-testid={testId}>
      {facts.map((fact) => (
        <div key={fact.label}>
          <dt>{fact.label}</dt>
          <dd>{fact.value}</dd>
          {fact.note && <dd className="note">{fact.note}</dd>}
        </div>
      ))}
    </dl>
  )
}

/** Le total, la moyenne et le mois le plus haut. */
export function AllMonths({ rows, testId }: { rows: Amount[]; testId: string }) {
  const months = monthsOf(rows)
  const [first] = months
  const last = months.at(-1)
  if (!first || !last) return null
  const total = months.reduce((sum, m) => sum + m.total, 0)
  const highest = months.reduce((best, m) => (m.total > best.total ? m : best))
  const ongoing = last.month === isoToday().slice(0, 7)
  const count = `${months.length} mois`
  const same = first.month.slice(0, 4) === last.month.slice(0, 4)
  const from = same ? monthName(first.month) : formatMonth(first.month).toLowerCase()
  const to = same ? monthName(last.month) : formatMonth(last.month).toLowerCase()
  return (
    <Facts
      testId={testId}
      facts={[
        {
          label: months.length === 1 ? `Total ${of(to)}` : `Total, ${of(from)} à ${to}`,
          value: formatXaf(total),
          note: ongoing ? `${count}, ${monthName(last.month)} en cours` : count,
        },
        // Un seul mois : la moyenne et le plus haut répéteraient le total.
        ...(months.length === 1
          ? []
          : [
              {
                label: 'Moyenne par mois',
                value: formatXaf(total / months.length),
                note: `sur les ${count}`,
              },
              {
                label: 'Mois le plus élevé',
                value: formatXaf(highest.total),
                note: formatMonth(highest.month).toLowerCase(),
              },
            ]),
      ]}
    />
  )
}

/** Le total du mois, comparé au précédent, et le nombre de lignes. */
export function OneMonth({
  rows,
  month,
  unit,
  income = false,
  count,
  testId,
}: {
  rows: Amount[]
  month: string
  /** Nombre de lignes, si ce n'est pas celui de `rows`. */
  count?: number
  /** « Dépenses », « Recettes ». */
  unit: string
  income?: boolean
  testId: string
}) {
  const before = monthAfter(month, -1)
  const ongoing = month === isoToday().slice(0, 7)
  return (
    <Facts
      testId={testId}
      facts={[
        {
          label: `Total ${of(monthName(month))}${ongoing ? ', en cours' : ''}`,
          value: formatXaf(totalOf(rows, month)),
        },
        {
          label: `Par rapport à ${monthName(before)}`,
          value: (
            <Variation
              now={totalOf(rows, month)}
              before={totalOf(rows, before)}
              month={before}
              income={income}
              short
            />
          ),
        },
        { label: unit, value: count ?? rows.filter((r) => r.period.startsWith(month)).length },
      ]}
    />
  )
}
