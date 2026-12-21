const RADIUS = 50
const TURN = 2 * Math.PI * RADIUS
// Petit espace blanc entre deux parts, pour les distinguer sans la couleur.
const GAP = 2.5

export type Slice = { key: string; label: string; value: string; part: number; color: string }

/** Anneau : la part de chacun dans un tout, avec sa légende écrite. */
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
  return (
    <div className="donut" data-testid={testId}>
      <svg viewBox="0 0 124 124" aria-hidden="true">
        <circle className="donut-all" cx="62" cy="62" r={RADIUS} />
        {slices.map((s, i) => {
          const length = s.part * TURN
          const drawn = slices.length > 1 ? Math.max(length - GAP, 1) : length
          return (
            <circle
              key={s.key}
              className={`donut-part ${s.color}`}
              cx="62"
              cy="62"
              r={RADIUS}
              strokeDasharray={`${drawn} ${TURN - drawn}`}
              strokeDashoffset={-(starts[i] ?? 0) * TURN}
              transform="rotate(-90 62 62)"
            >
              <title>{`${s.label} : ${s.value}`}</title>
            </circle>
          )
        })}
        {slices.map((s, i) => {
          // Le pourcentage sur l'anneau, au milieu de la part ; trop petite, la part n'en a pas.
          if (s.part < 0.06) return null
          const angle = ((starts[i] ?? 0) + s.part / 2) * 2 * Math.PI - Math.PI / 2
          return (
            <text
              key={`${s.key}-part`}
              x={62 + RADIUS * Math.cos(angle)}
              y={62 + RADIUS * Math.sin(angle) + 3}
              className={`donut-label ${s.color}`}
              textAnchor="middle"
            >
              {`${Math.round(s.part * 100)}\u202f%`}
            </text>
          )
        })}
        <text x="62" y="61" className="donut-total" textAnchor="middle">
          {center}
        </text>
        <text x="62" y="75" className="donut-caption" textAnchor="middle">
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
