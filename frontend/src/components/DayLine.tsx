import { useId, useState } from 'react'

import { formatDay, formatXaf, isoToday, monthName } from '../format'
import { daysIn } from '../months'
import { useWidth } from './useWidth'

// Un seul mois, jour par jour : même style que la courbe par mois (aire et ligne). On passe sur un
// jour (souris, doigt ou clavier) pour lire ses montants. Rien n'est tracé après aujourd'hui.

const SHORT = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 })
const HEIGHT = 250
const LEFT = 48
const RIGHT = 20
const TOP = 16
const BOTTOM = 28

export type DaySeries = {
  label: string
  tone: 'income' | 'spending'
  rows: { day: string; amount: number }[]
}

/** Plus petit palier « rond » (1, 2 ou 5 × 10ⁿ) qui couvre la valeur en deux ou trois pas. */
function step(max: number): number {
  const raw = max / 2.5
  const power = 10 ** Math.floor(Math.log10(Math.max(raw, 1)))
  return ([1, 2, 5, 10].find((f) => f * power >= raw) ?? 10) * power
}

export default function DayLine({
  month,
  series,
  label,
  cumulative = false,
  limit,
  testId,
}: {
  month: string
  series: DaySeries[]
  label: string
  /** Additionne depuis le début du mois. */
  cumulative?: boolean
  /** Un repère à ne pas dépasser (budget), en pointillés. */
  limit?: { label: string; amount: number }
  testId: string
}) {
  const [today] = useState(isoToday)
  const gradient = useId()
  const { ref, width } = useWidth<HTMLElement>(900)
  const [active, setActive] = useState<number | null>(null)
  const days = daysIn(month)
  // Un jour déjà saisi en avance reste visible, même après aujourd'hui.
  const latest = Math.max(
    0,
    ...series.flatMap((s) => s.rows.map((r) => Number(r.day.slice(8, 10)))),
  )
  const end = today.startsWith(month) ? Math.max(Number(today.slice(8, 10)), latest) : days
  const lines = series.map((s) => {
    const each = Array.from({ length: end }, () => 0)
    for (const row of s.rows) {
      const at = Number(row.day.slice(8, 10)) - 1
      if (row.day.startsWith(month) && at < end) each[at] = (each[at] ?? 0) + row.amount
    }
    let sum = 0
    return { ...s, values: cumulative ? each.map((v) => (sum += v)) : each }
  })
  const max = Math.max(1, limit?.amount ?? 0, ...lines.flatMap((l) => l.values))
  const tick = step(max)
  const top = tick * Math.ceil(max / tick)
  const ticks = Array.from({ length: Math.round(top / tick) + 1 }, (_, i) => i * tick)
  const plot = width - LEFT - RIGHT
  const gap = plot / Math.max(days - 1, 1)
  const x = (i: number) => LEFT + i * gap
  const y = (value: number) => TOP + (HEIGHT - TOP - BOTTOM) * (1 - value / top)
  const base = y(0)
  const marks = [1, 7, 14, 21, days]
  const now = today.startsWith(month) ? end : null
  const dayOf = (i: number) => `${month}-${String(i + 1).padStart(2, '0')}`

  return (
    <figure className="flow day-line" ref={ref} onPointerLeave={() => setActive(null)}>
      {(lines.length > 1 || limit) && (
        <p className="legend">
          {lines.map((l) => (
            <span key={l.label} className={`legend-${l.tone}`}>
              {l.label}
            </span>
          ))}
          {limit && <span className="legend-limit">{limit.label}</span>}
        </p>
      )}
      <div className="flow-plot">
        <svg width={width} height={HEIGHT} role="img" aria-label={label} data-testid={testId}>
          {ticks.map((value) => (
            <g key={value}>
              <line className="grid" x1={LEFT} x2={width - RIGHT} y1={y(value)} y2={y(value)} />
              <text x={LEFT - 8} y={y(value) + 4} textAnchor="end">
                {SHORT.format(value)}
              </text>
            </g>
          ))}
          {marks.map((day) => (
            <text
              key={day}
              x={x(day - 1)}
              y={HEIGHT - 8}
              textAnchor={day === days ? 'end' : 'middle'}
              // « auj. » prend la place d'un repère trop proche.
              opacity={now !== null && Math.abs(day - now) * gap < 34 && day !== now ? 0 : 1}
            >
              {day === now ? 'auj.' : day}
            </text>
          ))}
          {now !== null && !marks.includes(now) && (
            <text x={x(now - 1)} y={HEIGHT - 8} textAnchor="middle">
              auj.
            </text>
          )}
          {limit && limit.amount > 0 && (
            <line
              className="limit"
              x1={LEFT}
              x2={width - RIGHT}
              y1={y(limit.amount)}
              y2={y(limit.amount)}
              data-testid={`${testId}-limit`}
            />
          )}
          {lines.map((line, n) => {
            const path = line.values.map((v, i) => `${x(i)},${y(v)}`).join(' L')
            return (
              <g key={line.label} className={line.tone}>
                <defs>
                  <linearGradient id={`${gradient}-${n}`} x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0%" className="area-top" />
                    <stop offset="100%" className="area-bottom" />
                  </linearGradient>
                </defs>
                <path
                  className="area"
                  d={`M${path} L${x(end - 1)},${base} L${x(0)},${base} Z`}
                  fill={`url(#${gradient}-${n})`}
                />
                <path className="curve" pathLength={1} d={`M${path}`} />
              </g>
            )
          })}
          {active !== null && (
            <line className="cursor" x1={x(active)} x2={x(active)} y1={TOP} y2={base} />
          )}
          {lines.map((line) => (
            <g key={line.label} className={line.tone}>
              <circle
                className="dot"
                cx={x(active ?? end - 1)}
                cy={y(line.values[active ?? end - 1] ?? 0)}
                r={active === null ? 4 : 5}
              />
            </g>
          ))}
          {Array.from({ length: end }, (_, i) => (
            <rect
              key={i}
              className="hit"
              x={x(i) - gap / 2}
              y={0}
              width={gap}
              height={HEIGHT}
              tabIndex={0}
              role="img"
              aria-label={`${formatDay(dayOf(i))} : ${lines.map((l) => `${l.label} ${formatXaf(l.values[i] ?? 0)}`).join(', ')}`}
              data-testid={`${testId}-day`}
              onPointerEnter={() => setActive(i)}
              onPointerDown={() => setActive(i)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
            />
          ))}
        </svg>
        {active !== null && (
          <div
            className={`flow-tip ${active >= days / 2 ? 'before' : 'after'}`}
            style={{ left: `${x(active)}px` }}
            data-testid={`${testId}-tip`}
          >
            <strong>
              {cumulative ? 'Au ' : ''}
              {formatDay(dayOf(active))}
            </strong>
            <dl className="plain">
              {lines.map((line) => (
                <div key={line.label}>
                  <dt>{line.label}</dt>
                  <dd>{formatXaf(line.values[active] ?? 0)}</dd>
                </div>
              ))}
              {limit && (
                <div>
                  <dt>{limit.label}</dt>
                  <dd>{formatXaf(limit.amount)}</dd>
                </div>
              )}
            </dl>
          </div>
        )}
      </div>
      <p className="sr-only">Du 1er au {`${end} ${monthName(month)}`}.</p>
    </figure>
  )
}
