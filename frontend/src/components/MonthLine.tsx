import { useState } from 'react'

import { formatMonth, formatXaf } from '../format'
import { useWidth } from './useWidth'

// Un mois par colonne, découpé par type : on voit d'un coup si ça monte, et ce qui pèse. On passe
// sur un mois pour lire ses montants ; le tableau reste affiché en dessous.

const SHORT = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 })
const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'short', timeZone: 'UTC' })
const HEIGHT = 250
const TOP = 26
const BOTTOM = 28
const SHOWN = 12
// Au-delà, les plus petits types sont réunis : trop de couleurs ne se lisent plus.
const TYPES = 5

export type Amount = { period: string; type: string; amount: number }

/** Les mois de la période, y compris ceux sans écriture : un trou se voit. */
function months(periods: string[]): string[] {
  const last = periods.toSorted().at(-1)
  const first = periods.toSorted()[0]
  if (!last || !first) return []
  const [year = 0, month = 1] = last.split('-').map(Number)
  return Array.from({ length: SHOWN }, (_, i) =>
    new Date(Date.UTC(year, month - SHOWN + i, 1)).toISOString().slice(0, 7),
  ).filter((m) => m >= first)
}

export default function MonthColumns({
  rows,
  label,
  income = false,
  testId,
}: {
  rows: Amount[]
  label: string
  // Des recettes : vert, comme partout ailleurs dans Jini.
  income?: boolean
  testId: string
}) {
  const { ref, width } = useWidth<HTMLElement>(900)
  const [active, setActive] = useState<number | null>(null)
  const shown = months(rows.map((r) => r.period.slice(0, 7)))
  const inside = rows.filter((r) => shown.includes(r.period.slice(0, 7)) && r.amount > 0)
  const totals = new Map<string, number>()
  for (const r of inside) totals.set(r.type, (totals.get(r.type) ?? 0) + r.amount)
  const ordered = [...totals].toSorted((a, b) => b[1] - a[1]).map(([type]) => type)
  const main = ordered.length > TYPES + 1 ? ordered.slice(0, TYPES) : ordered
  const types = main.length < ordered.length ? [...main, 'Le reste'] : main
  const all = shown.map((month) => {
    const parts = types.map((type) =>
      inside
        .filter(
          (r) =>
            r.period.startsWith(month) &&
            (r.type === type || (type === 'Le reste' && !main.includes(r.type))),
        )
        .reduce((sum, r) => sum + r.amount, 0),
    )
    return { month, parts, total: parts.reduce((sum, p) => sum + p, 0) }
  })
  // Les mois vides d'avant la première écriture n'apprennent rien.
  const columns = all.slice(
    Math.max(
      all.findIndex((c) => c.total > 0),
      0,
    ),
  )
  if (columns.length === 0 || types.length === 0) return null
  const max = Math.max(...columns.map((c) => c.total), 1)
  const step = width / columns.length
  const bar = Math.min(step * 0.6, 64)
  const scale = (HEIGHT - TOP - BOTTOM) / max
  const open = active === null ? undefined : columns[active]
  const middle = (i: number) => step * i + step / 2
  const color = (i: number) => {
    if (income && i === 0) return 'income'
    return types[i] === 'Le reste' ? 'person-other' : `person-${i}`
  }
  return (
    <figure className="flow month-columns" ref={ref} onPointerLeave={() => setActive(null)}>
      {types.length > 1 && (
        <p className="legend">
          {types.map((type, i) => (
            <span key={type}>
              <i className={`swatch ${color(i)}`} aria-hidden="true" />
              {type}
            </span>
          ))}
        </p>
      )}
      <div className="flow-plot">
        <svg width={width} height={HEIGHT} role="img" aria-label={label} data-testid={testId}>
          <line className="grid" x1={0} x2={width} y1={HEIGHT - BOTTOM} y2={HEIGHT - BOTTOM} />
          {columns.map((c, i) => {
            let y = HEIGHT - BOTTOM
            return (
              <g key={c.month} className={active !== null && active !== i ? 'faded' : undefined}>
                {c.parts.map((part, k) => {
                  if (part === 0) return null
                  const height = part * scale
                  y -= height
                  return (
                    <rect
                      key={types[k]}
                      className={color(k)}
                      x={middle(i) - bar / 2}
                      y={y}
                      width={bar}
                      height={Math.max(height - 2, 1)}
                      rx={2}
                    />
                  )
                })}
                {c.total > 0 && step > 38 && (
                  <text className="current" x={middle(i)} y={y - 8} textAnchor="middle">
                    {SHORT.format(c.total)}
                  </text>
                )}
                <text x={middle(i)} y={HEIGHT - 8} textAnchor="middle">
                  {MONTH.format(new Date(`${c.month}-01T00:00:00Z`))}
                </text>
              </g>
            )
          })}
          {columns.map((c, i) => (
            <rect
              key={c.month}
              className="hit"
              x={step * i}
              y={0}
              width={step}
              height={HEIGHT}
              tabIndex={0}
              role="img"
              aria-label={`${formatMonth(c.month)} : ${formatXaf(c.total)}`}
              data-testid="month-column"
              onPointerEnter={() => setActive(i)}
              onPointerDown={() => setActive(i)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
            />
          ))}
        </svg>
        {open && active !== null && (
          <div
            className={`flow-tip ${active >= columns.length / 2 ? 'before' : 'after'}`}
            style={{ left: `${middle(active)}px` }}
            data-testid="month-tip"
          >
            <strong>{formatMonth(open.month)}</strong>
            <dl className="plain">
              {open.parts.map((part, i) =>
                part > 0 ? (
                  <div key={types[i]}>
                    <dt>
                      <i className={`swatch ${color(i)}`} aria-hidden="true" />
                      {types[i]}
                    </dt>
                    <dd>{formatXaf(part)}</dd>
                  </div>
                ) : null,
              )}
              <div>
                <dt>Total</dt>
                <dd>{formatXaf(open.total)}</dd>
              </div>
            </dl>
          </div>
        )}
      </div>
    </figure>
  )
}
