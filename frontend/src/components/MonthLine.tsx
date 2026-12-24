import { useId, useState } from 'react'

import { area as surface, smooth, split } from '../curve'
import { formatMonth, formatXaf } from '../format'
import type { Amount } from '../months'
import { useWidth } from './useWidth'

// Une courbe par mois, comme un cours de bourse : le total relié de mois en mois, la surface
// dessous, l'échelle à gauche. En haut, le dernier mois et son évolution sur un mois. On passe sur
// un mois (souris, doigt ou clavier) pour lire son détail par type ; le mois en cours n'est pas
// fini, son trait est en pointillés pour ne pas se lire comme une chute.

const SHORT = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 })
const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'short', timeZone: 'UTC' })
const PERCENT = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0, signDisplay: 'always' })
const HEIGHT = 250
const LEFT = 48
const RIGHT = 16
const TOP = 16
const BOTTOM = 28
// Trois ans au plus : au-delà, la courbe ne se lit plus.
const SHOWN = 36
const OTHERS = 'Le reste'
// Au-delà, les plus petits types sont réunis dans le détail.
const TYPES = 5

/** Les mois de la période, y compris ceux sans écriture : un trou se voit. */
function months(periods: string[]): string[] {
  const sorted = periods.toSorted()
  const first = sorted[0]
  const last = sorted.at(-1)
  if (!last || !first) return []
  const [year = 0, month = 1] = last.split('-').map(Number)
  return Array.from({ length: SHOWN }, (_, i) =>
    new Date(Date.UTC(year, month - SHOWN + i, 1)).toISOString().slice(0, 7),
  ).filter((m) => m >= first)
}

/** Plus petit palier « rond » (1, 2 ou 5 × 10ⁿ) qui couvre la valeur en trois ou quatre pas. */
function tick(max: number): number {
  const raw = max / 3.5
  const power = 10 ** Math.floor(Math.log10(Math.max(raw, 1)))
  const factor = [1, 2, 5, 10].find((f) => f * power >= raw) ?? 10
  return factor * power
}

export default function MonthLine({
  rows,
  label,
  income = false,
  limits,
  testId,
  today: given,
}: {
  rows: Amount[]
  label: string
  // Des recettes : vert, comme partout ailleurs dans Jini ; des dépenses : bleu.
  income?: boolean
  // Un repère par mois (le budget, « 2026-12 » → montant), en pointillés.
  limits?: { label: string; months: ReadonlyMap<string, number> }
  testId: string
  today?: Date
}) {
  const [now] = useState(() => new Date())
  const today = given ?? now
  const gradient = useId()
  const { ref, width } = useWidth<HTMLElement>(900)
  const [active, setActive] = useState<number | null>(null)
  const shown = months(rows.map((r) => r.period.slice(0, 7)))
  const inside = rows.filter((r) => shown.includes(r.period.slice(0, 7)) && r.amount > 0)
  const totals = new Map<string, number>()
  for (const r of inside) totals.set(r.type, (totals.get(r.type) ?? 0) + r.amount)
  const ordered = [...totals].toSorted((a, b) => b[1] - a[1]).map(([type]) => type)
  const main = ordered.length > TYPES + 1 ? ordered.slice(0, TYPES) : ordered
  const types = main.length < ordered.length ? [...main, OTHERS] : main
  const all = shown.map((month) => {
    const parts = types.map((type) =>
      inside
        .filter(
          (r) =>
            r.period.startsWith(month) &&
            (r.type === type || (type === OTHERS && !main.includes(r.type))),
        )
        .reduce((sum, r) => sum + r.amount, 0),
    )
    return { month, parts, total: parts.reduce((sum, p) => sum + p, 0) }
  })
  // Les mois vides d'avant la première écriture n'apprennent rien.
  const points = all.slice(
    Math.max(
      all.findIndex((p) => p.total > 0),
      0,
    ),
  )
  if (points.length === 0 || types.length === 0) return null

  const current = today.toISOString().slice(0, 7)
  const ongoing = points.at(-1)?.month === current
  const last = points.at(-1)
  // Le mois en cours n'est pas fini : on cite le dernier mois complet et son évolution.
  const at = ongoing && points.length > 1 ? points.length - 2 : points.length - 1
  const reference = points[at]
  const before = points[at - 1]
  const change =
    reference && before && before.total > 0 ? (reference.total - before.total) / before.total : null

  const highest = Math.max(
    ...points.map((p) => Math.max(p.total, limits?.months.get(p.month) ?? 0)),
    1,
  )
  const step = tick(highest)
  const top = step * Math.ceil(highest / step)
  const plot = width - LEFT - RIGHT
  const x = (i: number) =>
    LEFT + (points.length === 1 ? plot / 2 : (plot * i) / (points.length - 1))
  const y = (value: number) => TOP + (HEIGHT - TOP - BOTTOM) * (1 - value / top)
  const base = y(0)
  const coords = points.map((p, i): [number, number] => [x(i), y(p.total)])
  const [firm, rest] = ongoing ? split(coords) : [smooth(coords), '']
  const area = surface(coords, base)
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, k) => k * step)
  const every = Math.ceil(
    points.length / Math.max(Math.floor(plot / (points.length > 12 ? 64 : 52)), 1),
  )
  const open = active === null ? undefined : points[active]
  const bounds = points.flatMap((p, i) => {
    const amount = limits?.months.get(p.month)
    return amount === undefined ? [] : [`${x(i)},${y(amount)}`]
  })
  // Un seul mois : un trait sur toute la largeur, sinon rien ne se verrait.
  const [only = ''] = bounds
  const limitPath =
    points.length === 1 && only
      ? `M${LEFT},${only.split(',')[1]} L${width - RIGHT},${only.split(',')[1]}`
      : `M${bounds.join(' L')}`
  const tone = income ? 'income' : 'spending'

  return (
    <figure className={`flow month-line ${tone}`} ref={ref} onPointerLeave={() => setActive(null)}>
      {reference && (
        <p className="quote" data-testid={`${testId}-quote`}>
          <span>{formatMonth(reference.month)}</span>
          <strong>{formatXaf(reference.total)}</strong>
          {change !== null && (
            <span className={change >= 0 ? 'up' : 'down'}>
              {change >= 0 ? '▲' : '▼'} {PERCENT.format(change * 100)} % sur un mois
            </span>
          )}
        </p>
      )}
      {limits && (
        <p className="legend">
          <span className={`legend-${tone}`}>Réel</span>
          <span className="legend-limit">{limits.label}</span>
        </p>
      )}
      <div className="flow-plot">
        <svg width={width} height={HEIGHT} role="img" aria-label={label} data-testid={testId}>
          <defs>
            <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" className="area-top" />
              <stop offset="100%" className="area-bottom" />
            </linearGradient>
          </defs>
          {ticks.map((value) => (
            <g key={value}>
              <line className="grid" x1={LEFT} x2={width - RIGHT} y1={y(value)} y2={y(value)} />
              <text x={LEFT - 8} y={y(value) + 4} textAnchor="end">
                {SHORT.format(value)}
              </text>
            </g>
          ))}
          <path className="area" d={area} fill={`url(#${gradient})`} />
          {coords.length > 1 && <path className="curve" pathLength={1} d={firm} />}
          {rest && <path className="curve ongoing" d={rest} />}
          {bounds.length > 0 && <path className="limit" d={limitPath} />}
          {points.map((p, i) =>
            i % every === 0 || i === points.length - 1 ? (
              <text
                key={p.month}
                // Centrée sous le dernier point, l'étiquette sortirait du graphique.
                x={x(i) + (i > 0 && i === points.length - 1 ? RIGHT : 0)}
                y={HEIGHT - 8}
                textAnchor={i > 0 && i === points.length - 1 ? 'end' : 'middle'}
              >
                {MONTH.format(new Date(`${p.month}-01T00:00:00Z`))}
                {points.length > 12 && ` ${p.month.slice(2, 4)}`}
              </text>
            ) : null,
          )}
          {open && active !== null && (
            <>
              <line className="cursor" x1={x(active)} x2={x(active)} y1={TOP} y2={base} />
              <circle className="dot" cx={x(active)} cy={y(open.total)} r={5} />
            </>
          )}
          {active === null && last && (
            <circle className="dot" cx={x(points.length - 1)} cy={y(last.total)} r={4} />
          )}
          {points.map((p, i) => (
            <rect
              key={p.month}
              className="hit"
              x={x(i) - plot / Math.max(points.length - 1, 1) / 2}
              y={0}
              width={plot / Math.max(points.length - 1, 1)}
              height={HEIGHT}
              tabIndex={0}
              role="img"
              aria-label={`${formatMonth(p.month)} : ${formatXaf(p.total)}`}
              data-testid="month-point"
              onPointerEnter={() => setActive(i)}
              onPointerDown={() => setActive(i)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
            />
          ))}
        </svg>
        {open && active !== null && (
          <div
            className={`flow-tip ${active >= points.length / 2 ? 'before' : 'after'}`}
            style={{ left: `${x(active)}px` }}
            data-testid="month-tip"
          >
            <strong>
              {formatMonth(open.month)}
              {open.month === current ? ' (en cours)' : ''}
            </strong>
            <dl className="plain">
              {open.parts.map((part, i) =>
                part > 0 ? (
                  <div key={types[i]}>
                    <dt>{types[i]}</dt>
                    <dd>{formatXaf(part)}</dd>
                  </div>
                ) : null,
              )}
              <div className="total">
                <dt>Total</dt>
                <dd>{formatXaf(open.total)}</dd>
              </div>
              {limits?.months.has(open.month) && (
                <div>
                  <dt>{limits.label}</dt>
                  <dd>{formatXaf(limits.months.get(open.month) ?? 0)}</dd>
                </div>
              )}
            </dl>
          </div>
        )}
      </div>
    </figure>
  )
}
