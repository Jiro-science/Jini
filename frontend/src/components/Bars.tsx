export type Bar = {
  key: string
  label: string
  // La valeur est toujours écrite : la longueur seule ne suffit pas.
  value: string
  // Part remplie de la piste, de 0 à 1.
  part: number
  // Part de la largeur occupée par la piste : utile quand les totaux diffèrent d'une ligne à
  // l'autre (souscrit de chaque associé).
  scale?: number
}

/** Barres horizontales, une par ligne : ce que c'est, combien, et la part du tout. */
export default function Bars({
  rows,
  tone = 'blue',
  testId,
}: {
  rows: Bar[]
  tone?: 'blue' | 'green'
  testId?: string
}) {
  return (
    <ul className={`bars ${tone}`} data-testid={testId}>
      {rows.map((row) => (
        <li key={row.key}>
          <span>{row.label}</span>
          <strong>{row.value}</strong>
          <i aria-hidden="true" style={{ width: `${(row.scale ?? 1) * 100}%` }}>
            <b style={{ width: `${Math.min(Math.max(row.part, 0), 1) * 100}%` }} />
          </i>
        </li>
      ))}
    </ul>
  )
}

/** Petite barre dans une cellule de tableau : compare les lignes d'un coup d'œil. */
export function CellBar({ part, tone = 'blue' }: { part: number; tone?: 'blue' | 'green' }) {
  return (
    <i className={`cell-bar ${tone}`} aria-hidden="true">
      <b style={{ width: `${Math.min(Math.max(part, 0), 1) * 100}%` }} />
    </i>
  )
}
