export type Bar = {
  key: string
  label: string
  // La valeur est toujours écrite : la longueur seule ne suffit pas.
  value: string
  // Part remplie de la piste, de 0 à 1.
  part: number
  // Couleur propre à la ligne (une personne) ; sinon celle de la liste.
  color?: string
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
          <i aria-hidden="true">
            <b
              className={row.color}
              style={{ width: `${Math.min(Math.max(row.part, 0), 1) * 100}%` }}
            />
          </i>
        </li>
      ))}
    </ul>
  )
}
