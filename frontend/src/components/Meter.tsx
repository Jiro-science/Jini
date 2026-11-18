// Jauge (indicateurs visuels, porteur 18/11/2026) : une piste neutre, un remplissage d'une
// seule teinte, la valeur toujours écrite à côté (jamais la couleur seule). `tone` : teinte
// d'état réservée (attente, ko) quand la jauge signale un état, sinon la teinte des données.
export default function Meter({
  value,
  label,
  tone,
  testId,
}: {
  value: number
  label: string
  tone?: 'attente' | 'ko'
  testId?: string
}) {
  const shown = Math.max(0, Math.round(value))
  const width = Math.min(100, shown)
  return (
    <div className="meter" title={`${label} : ${shown} %`}>
      <div
        className="meter-track"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={width}
      >
        <div className={`meter-fill${tone ? ` ${tone}` : ''}`} style={{ width: `${width}%` }} />
      </div>
      <span className="meter-value" data-testid={testId}>
        {shown} %
      </span>
    </div>
  )
}
