import type { MonthlyReport } from '../api'
import { formatXaf } from '../format'

// Recettes et dépenses des derniers mois (accueil). Deux courbes nommées au bout de leur trait :
// la couleur n'est jamais seule à dire laquelle est laquelle.

const SHORT = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 })
const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'short' })
const LONG = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric' })

const HEIGHT = 250
const LEFT = 44
const RIGHT = 14
const TOP = 14
const BOTTOM = 28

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

export default function FlowChart({
  series,
  testId = 'home-chart',
  width: WIDTH = 560,
}: {
  series: MonthlyReport['series']
  testId?: string
  // Largeur du dessin : plus grande dans un cadre large, pour garder la même taille de texte.
  width?: number
}) {
  const max = Math.max(
    ...series.flatMap((p) => [Number(p.expenses_xaf), Number(p.revenues_xaf)]),
    1,
  )
  const tick = step(max)
  const ticks = Array.from({ length: Math.ceil(max / tick) + 1 }, (_, i) => i * tick)
  const top = ticks.at(-1) ?? max
  const x = (i: number) => LEFT + (i * (WIDTH - LEFT - RIGHT)) / Math.max(series.length - 1, 1)
  const y = (value: number) => HEIGHT - BOTTOM - (value / top) * (HEIGHT - TOP - BOTTOM)
  const lines = [
    { key: 'revenues', label: 'Recettes', values: series.map((p) => Number(p.revenues_xaf)) },
    { key: 'expenses', label: 'Dépenses', values: series.map((p) => Number(p.expenses_xaf)) },
  ]
  return (
    <figure className="flow">
      <p className="legend">
        {lines.map((line) => (
          <span key={line.key} className={`legend-${line.key}`}>
            {line.label}
          </span>
        ))}
      </p>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Recettes et dépenses des derniers mois"
        data-testid={testId}
      >
        {ticks.map((value) => (
          <g key={value}>
            <line className="grid" x1={LEFT} x2={WIDTH} y1={y(value)} y2={y(value)} />
            <text x={LEFT - 8} y={y(value) + 4} textAnchor="end">
              {SHORT.format(value)}
            </text>
          </g>
        ))}
        {series.map((point, i) => (
          <text key={point.month} x={x(i)} y={HEIGHT - 6} textAnchor="middle">
            {MONTH.format(at(point.month))}
          </text>
        ))}
        {lines.map((line) => (
          <g key={line.key} className={`flow-${line.key}`}>
            <polyline points={line.values.map((v, i) => `${x(i)},${y(v)}`).join(' ')} />
            {line.values.map((v, i) => (
              <circle key={i} cx={x(i)} cy={y(v)} r="4">
                <title>{`${line.label}, ${LONG.format(at(series[i]?.month ?? ''))} : ${formatXaf(v)}`}</title>
              </circle>
            ))}
          </g>
        ))}
      </svg>
    </figure>
  )
}
