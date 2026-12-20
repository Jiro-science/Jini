import type { CapitalView } from '../api'

// Graphiques du capital (SPEC §6.B) : répartition, souscrit et libéré, évolution dans le temps.
// SVG simple, sans dépendance. Couleurs : le bleu et le vert de la charte (ADR-0047), jetons CSS
// --serie-1 et --serie-2 ; les textes restent dans les couleurs du texte. Chaque barre porte sa
// valeur, et le tableau de répartition reste affiché (vue en tableau). Survol : infobulle native et mise en évidence de la marque.

const NUMBER = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const SHORT = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 })
const DAY = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium' })

const WIDTH = 460
// Un nom long est abrégé : le nom entier reste dans l'infobulle et dans la liste.
const brief = (name: string) => (name.length > 20 ? `${name.slice(0, 19)}…` : name)
const LABEL = 168
const ROW = 34
const BAR = 16

export default function CapitalCharts({ view }: { view: CapitalView }) {
  const lines = view.positions.filter((p) => p.shares > 0)
  return (
    <section className="charts" data-testid="capital-charts">
      {lines.length > 0 && <Distribution positions={lines} />}
      {view.positions.some((p) => p.subscribed_xaf !== null && Number(p.subscribed_xaf) > 0) && (
        <SubscribedPaid positions={view.positions} />
      )}
      {view.history.length > 0 && <Evolution history={view.history} />}
    </section>
  )
}

function Distribution({ positions }: { positions: CapitalView['positions'] }) {
  const height = positions.length * ROW + 8
  const span = WIDTH - LABEL - 70
  // La plus grande part remplit la largeur : les écarts se voient mieux, la valeur est écrite.
  const top = Math.max(...positions.map((p) => Number(p.percent)), 1)
  return (
    <figure>
      <figcaption>Répartition du capital (actions effectives)</figcaption>
      <svg
        viewBox={`0 0 ${WIDTH} ${height}`}
        role="img"
        aria-label="Répartition du capital"
        data-testid="chart-distribution"
      >
        {positions.map((p, i) => {
          const share = Number(p.percent)
          const y = i * ROW + 6
          const width = Math.max((share / top) * span, 2)
          return (
            <g key={p.shareholder_id} className="mark">
              <title>{`${p.name} : ${NUMBER.format(p.shares)} actions, ${p.percent.replace('.', ',')} %`}</title>
              <text x={LABEL - 8} y={y + BAR - 2} className="chart-label" textAnchor="end">
                {brief(p.name)}
              </text>
              <rect x={LABEL} y={y} width={width} height={BAR} rx={4} className="serie-1" />
              <text x={LABEL + width + 6} y={y + BAR - 2} className="chart-value">
                {p.percent.replace('.', ',')} %
              </text>
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

function SubscribedPaid({ positions }: { positions: CapitalView['positions'] }) {
  const lines = positions.filter((p) => p.subscribed_xaf !== null && Number(p.subscribed_xaf) > 0)
  const max = Math.max(...lines.map((p) => Number(p.subscribed_xaf)), 1)
  const span = WIDTH - LABEL - 80
  const group = 2 * BAR + 2 + 14
  const height = lines.length * group + 30
  return (
    <figure>
      <figcaption>Souscrit et libéré (XAF)</figcaption>
      <p className="legend">
        <span className="swatch serie-1" /> Souscrit <span className="swatch serie-2" /> Libéré
      </p>
      <svg
        viewBox={`0 0 ${WIDTH} ${height}`}
        role="img"
        aria-label="Souscrit et libéré"
        data-testid="chart-paid"
      >
        {lines.map((p, i) => {
          const y = i * group + 4
          const subscribed = Number(p.subscribed_xaf)
          const paid = Number(p.paid_xaf ?? 0)
          return (
            <g key={p.shareholder_id}>
              <text x={LABEL - 8} y={y + BAR + 4} className="chart-label" textAnchor="end">
                {brief(p.name)}
              </text>
              {[
                { value: subscribed, cls: 'serie-1', label: 'Souscrit', dy: 0 },
                { value: paid, cls: 'serie-2', label: 'Libéré', dy: BAR + 2 },
              ].map((bar) => {
                const width = Math.max((bar.value / max) * span, 2)
                return (
                  <g key={bar.label} className="mark">
                    <title>{`${p.name}, ${bar.label} : ${NUMBER.format(bar.value)} XAF`}</title>
                    <rect
                      x={LABEL}
                      y={y + bar.dy}
                      width={width}
                      height={BAR}
                      rx={4}
                      className={bar.cls}
                    />
                    <text x={LABEL + width + 6} y={y + bar.dy + BAR - 3} className="chart-value">
                      {SHORT.format(bar.value)}
                    </text>
                  </g>
                )
              })}
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

function Evolution({ history }: { history: CapitalView['history'] }) {
  const height = 180
  const left = 56
  const bottom = 24
  const times = history.map((h) => new Date(h.at).getTime())
  const start = Math.min(...times)
  const end = Math.max(...times)
  const max = Math.max(...history.map((h) => h.total_shares), 1)
  const x = (t: number) =>
    left + (end === start ? 0 : ((t - start) / (end - start)) * (WIDTH - left - 16))
  const y = (v: number) => height - bottom - (v / max) * (height - bottom - 12)
  // Courbe en escalier : le total change à chaque effet.
  let path = `M ${x(times[0] ?? start)} ${y(0)}`
  history.forEach((h, i) => {
    path += ` L ${x(times[i] ?? start)} ${y(i === 0 ? 0 : (history[i - 1]?.total_shares ?? 0))} L ${x(times[i] ?? start)} ${y(h.total_shares)}`
  })
  return (
    <figure>
      <figcaption>Évolution du nombre d'actions effectives</figcaption>
      <svg
        viewBox={`0 0 ${WIDTH} ${height}`}
        role="img"
        aria-label="Évolution du capital"
        data-testid="chart-evolution"
      >
        <line x1={left} x2={WIDTH - 16} y1={y(0)} y2={y(0)} className="axis" />
        <text x={left - 6} y={y(max) + 4} className="chart-label" textAnchor="end">
          {SHORT.format(max)}
        </text>
        <text x={left - 6} y={y(0) + 4} className="chart-label" textAnchor="end">
          0
        </text>
        <path d={path} className="line serie-1-stroke" fill="none" />
        {history.map((h, i) => (
          <g key={`${h.at}-${i}`} className="mark">
            <title>{`${DAY.format(new Date(h.at))} : ${NUMBER.format(h.total_shares)} actions`}</title>
            <circle
              cx={x(times[i] ?? start)}
              cy={y(h.total_shares)}
              r={5}
              className="serie-1 point"
            />
          </g>
        ))}
        <text x={left} y={height - 6} className="chart-label">
          {DAY.format(new Date(start))}
        </text>
        <text x={WIDTH - 16} y={height - 6} className="chart-label" textAnchor="end">
          {DAY.format(new Date(end))}
        </text>
      </svg>
    </figure>
  )
}
