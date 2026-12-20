import { useState } from 'react'

import type { MonthlyReport } from '../api'
import { formatXaf } from '../format'
import { useWidth } from './useWidth'

// Recettes et dépenses des derniers mois (accueil, rapport mensuel). On passe sur un mois (souris,
// doigt ou clavier) pour lire ses montants et son solde. Le mois en cours n'est pas fini : son
// trait est en pointillés, sinon il se lirait comme une chute.

const SHORT = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 })
const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'short' })
const LONG = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric' })

const HEIGHT = 250
const LEFT = 48
const RIGHT = 24
const TOP = 14
const BOTTOM = 30

function at(month: string): Date {
  return new Date(`${month.slice(0, 10)}T12:00:00`)
}

/** Plus petit palier « rond » (1, 2 ou 5 × 10ⁿ) qui couvre la valeur en deux ou trois pas. */
function step(max: number): number {
  const raw = max / 2.5
  const power = 10 ** Math.floor(Math.log10(Math.max(raw, 1)))
  const factor = [1, 2, 5, 10].find((f) => f * power >= raw) ?? 10
  return factor * power
}

function isCurrent(month: string | undefined, today: Date): boolean {
  if (!month) return false
  const date = at(month)
  return date.getFullYear() === today.getFullYear() && date.getMonth() === today.getMonth()
}

export default function FlowChart({
  series,
  testId = 'home-chart',
}: {
  series: MonthlyReport['series']
  testId?: string
}) {
  const { ref, width } = useWidth<HTMLElement>(560)
  const [today] = useState(() => new Date())
  const [active, setActive] = useState<number | null>(null)
  const max = Math.max(
    ...series.flatMap((p) => [Number(p.expenses_xaf), Number(p.revenues_xaf)]),
    1,
  )
  const tick = step(max)
  const ticks = Array.from({ length: Math.ceil(max / tick) + 1 }, (_, i) => i * tick)
  const top = ticks.at(-1) ?? max
  const gap = (width - LEFT - RIGHT) / Math.max(series.length - 1, 1)
  const x = (i: number) => LEFT + i * gap
  const y = (value: number) => HEIGHT - BOTTOM - (value / top) * (HEIGHT - TOP - BOTTOM)
  const last = series.length - 1
  const ongoing = last > 0 && isCurrent(series[last]?.month, today)
  const solid = ongoing ? last : last + 1
  // Sur téléphone, un mois sur deux suffit quand ils sont serrés.
  const every = gap < 36 ? 2 : 1
  const lines = [
    { key: 'expenses', label: 'Dépenses', values: series.map((p) => Number(p.expenses_xaf)) },
    { key: 'revenues', label: 'Recettes', values: series.map((p) => Number(p.revenues_xaf)) },
  ]
  const points = (values: number[], from: number, to: number) =>
    values
      .slice(from, to)
      .map((v, i) => `${x(from + i)},${y(v)}`)
      .join(' ')
  const shown = active === null ? undefined : series[active]
  return (
    <figure className="flow" ref={ref} onPointerLeave={() => setActive(null)}>
      <p className="legend">
        <span className="legend-revenues">Recettes</span>
        <span className="legend-expenses">Dépenses</span>
        {ongoing && <span className="legend-ongoing">Mois en cours</span>}
      </p>
      <div className="flow-plot">
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label="Recettes et dépenses des derniers mois"
          data-testid={testId}
        >
          {ticks.map((value) => (
            <g key={value}>
              <line className="grid" x1={LEFT} x2={width} y1={y(value)} y2={y(value)} />
              <text x={LEFT - 10} y={y(value) + 4} textAnchor="end">
                {SHORT.format(value)}
              </text>
            </g>
          ))}
          {active !== null && (
            <line className="cursor" x1={x(active)} x2={x(active)} y1={TOP} y2={y(0)} />
          )}
          {series.map(
            (point, i) =>
              (last - i) % every === 0 && (
                <text
                  key={point.month}
                  className={i === active ? 'current' : undefined}
                  x={x(i)}
                  y={HEIGHT - 8}
                  textAnchor="middle"
                >
                  {MONTH.format(at(point.month))}
                </text>
              ),
          )}
          {lines.map((line) => (
            <g key={line.key} className={`flow-${line.key}`}>
              <polygon
                points={`${x(0)},${y(0)} ${points(line.values, 0, last + 1)} ${x(last)},${y(0)}`}
              />
              <polyline points={points(line.values, 0, solid)} />
              {ongoing && (
                <polyline className="ongoing" points={points(line.values, last - 1, last + 1)} />
              )}
              {line.values.map((v, i) => (
                <circle key={i} cx={x(i)} cy={y(v)} r={i === active ? 5.5 : 4} />
              ))}
            </g>
          ))}
          {/* Toute la colonne du mois répond, pas seulement le point. */}
          {series.map((point, i) => (
            <rect
              key={point.month}
              className="hit"
              x={x(i) - gap / 2}
              y={0}
              width={gap}
              height={HEIGHT}
              tabIndex={0}
              role="img"
              aria-label={`${LONG.format(at(point.month))} : recettes ${formatXaf(point.revenues_xaf)}, dépenses ${formatXaf(point.expenses_xaf)}`}
              data-testid="flow-month"
              onPointerEnter={() => setActive(i)}
              onPointerDown={() => setActive(i)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
            />
          ))}
        </svg>
        {shown && active !== null && (
          <div
            className={`flow-tip ${active > last / 2 ? 'before' : 'after'}`}
            style={{ left: `${x(active)}px` }}
            data-testid="flow-tip"
          >
            <strong>{LONG.format(at(shown.month))}</strong>
            <dl>
              <dt className="legend-revenues">Recettes</dt>
              <dd>{formatXaf(shown.revenues_xaf)}</dd>
              <dt className="legend-expenses">Dépenses</dt>
              <dd>{formatXaf(shown.expenses_xaf)}</dd>
              <dt>Solde</dt>
              <dd>{formatXaf(Number(shown.revenues_xaf) - Number(shown.expenses_xaf))}</dd>
            </dl>
          </div>
        )}
      </div>
    </figure>
  )
}
