import { changeState, type Line, type Notify } from './api'

const LEVELS: { value: Notify; label: string }[] = [
  { value: 'all', label: 'Tout' },
  { value: 'mentions', label: 'Mentions et réponses seulement' },
  { value: 'none', label: 'Rien' },
]

/** Mes réglages d'une conversation : ils ne changent rien pour les autres. */
export default function ForMe({
  line,
  run,
}: {
  line: Line
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  return (
    <section>
      <h3>Pour moi</h3>
      <fieldset className="levels">
        <legend>Me prévenir</legend>
        {LEVELS.map(({ value, label }) => (
          <label className="check" key={value}>
            <input
              type="radio"
              name="notify"
              checked={line.notify === value}
              onChange={() => void run(() => changeState(line.id, { notify: value }))}
              data-testid={`notify-${value}`}
            />
            {label}
          </label>
        ))}
      </fieldset>
      <label className="check">
        <input
          type="checkbox"
          checked={line.pinned}
          onChange={() => void run(() => changeState(line.id, { pinned: !line.pinned }))}
          data-testid="detail-pinned"
        />
        Garder en haut de ma liste
      </label>
      {line.kind === 'channel' && (
        <label className="check">
          <input
            type="checkbox"
            checked={line.hidden}
            onChange={() => void run(() => changeState(line.id, { hidden: !line.hidden }))}
            data-testid="detail-hidden"
          />
          <span>
            Masquer ce canal
            <small>Il ne me prévient plus, sauf si on me mentionne en personne.</small>
          </span>
        </label>
      )}
    </section>
  )
}
