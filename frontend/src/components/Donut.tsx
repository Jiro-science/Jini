const RADIUS = 50
const TURN = 2 * Math.PI * RADIUS
// Petit espace blanc entre deux parts, pour les distinguer sans la couleur.
const GAP = 2.5
const CENTER = 62
// Bord extérieur de l'anneau (rayon + demi-épaisseur du trait).
const OUTER = RADIUS + 9
// Les pourcentages sont écrits dehors, au bout d'un trait, de part et d'autre de l'anneau.
const REACH = 88
const LINE = 14.5
const SMALLEST = 0.03

export type Slice = { key: string; label: string; value: string; part: number; color: string }

type Label = {
  key: string
  color: string
  text: string
  side: 1 | -1
  x: number
  y: number
  y0: number
}

/** Place les étiquettes d'un côté sans qu'elles se chevauchent. */
function spread(labels: Label[]): Label[] {
  const sorted = labels.toSorted((a, b) => a.y0 - b.y0)
  let previous = -Infinity
  for (const label of sorted) {
    label.y = Math.max(label.y0, previous + LINE)
    previous = label.y
  }
  // Trop bas : on remonte le tout depuis le bas.
  let next = Infinity
  for (const label of sorted.toReversed()) {
    label.y = Math.min(label.y, next - LINE, CENTER * 2 + 4)
    next = label.y
  }
  return sorted
}

/** Anneau : la part de chacun dans un tout, avec ses pourcentages dehors et sa légende écrite. */
export default function Donut({
  slices,
  center,
  caption,
  testId,
}: {
  slices: Slice[]
  center: string
  caption: string
  testId: string
}) {
  const starts = slices.map((_, i) => slices.slice(0, i).reduce((sum, s) => sum + s.part, 0))
  const labels: Label[] = slices.flatMap((s, i) => {
    if (s.part < SMALLEST) return []
    const angle = ((starts[i] ?? 0) + s.part / 2) * 2 * Math.PI - Math.PI / 2
    const side: 1 | -1 = Math.cos(angle) >= 0 ? 1 : -1
    const y0 = CENTER + (OUTER + 10) * Math.sin(angle)
    return [
      {
        key: s.key,
        color: s.color,
        text: `${Math.round(s.part * 100)} %`,
        side,
        x: angle,
        y: y0,
        y0,
      },
    ]
  })
  const placed = [
    ...spread(labels.filter((l) => l.side === 1)),
    ...spread(labels.filter((l) => l.side === -1)),
  ]
  return (
    <div className="donut" data-testid={testId}>
      <svg viewBox="-46 -6 216 136" aria-hidden="true">
        <circle className="donut-all" cx={CENTER} cy={CENTER} r={RADIUS} />
        {slices.map((s, i) => {
          const length = s.part * TURN
          const drawn = slices.length > 1 ? Math.max(length - GAP, 1) : length
          return (
            <circle
              key={s.key}
              className={`donut-part ${s.color}`}
              cx={CENTER}
              cy={CENTER}
              r={RADIUS}
              strokeDasharray={`${drawn} ${TURN - drawn}`}
              strokeDashoffset={-(starts[i] ?? 0) * TURN}
              transform={`rotate(-90 ${CENTER} ${CENTER})`}
            >
              <title>{`${s.label} : ${s.value}`}</title>
            </circle>
          )
        })}
        {placed.map((l) => {
          // `x` porte l'angle du milieu de la part : le trait part du bord de l'anneau.
          const fromX = CENTER + OUTER * Math.cos(l.x)
          const fromY = CENTER + OUTER * Math.sin(l.x)
          const elbowX = CENTER + (OUTER + 8) * Math.cos(l.x)
          const endX = CENTER + l.side * REACH
          return (
            <g key={`${l.key}-label`} className={`donut-callout ${l.color}`}>
              <polyline points={`${fromX},${fromY} ${elbowX},${l.y} ${endX},${l.y}`} />
              <circle cx={endX} cy={l.y} r={1.8} />
              <text
                x={endX + l.side * 4}
                y={l.y + 3.3}
                textAnchor={l.side === 1 ? 'start' : 'end'}
                className="donut-label"
              >
                {l.text}
              </text>
            </g>
          )
        })}
        <text x={CENTER} y="61" className="donut-total" textAnchor="middle">
          {center}
        </text>
        <text x={CENTER} y="75" className="donut-caption" textAnchor="middle">
          {caption}
        </text>
      </svg>
      <ul>
        {slices.map((s) => (
          <li key={s.key}>
            <i className={`swatch ${s.color}`} aria-hidden="true" />
            <span>{s.label}</span>
            <strong>{s.value}</strong>
          </li>
        ))}
      </ul>
    </div>
  )
}
