import { useState } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import { clearStatus, setStatus, type PersonStatus } from './api'
import { formatUntil } from './dates'

const IDEAS = ['En réunion', 'En déplacement', 'Absent']
const ENDS = {
  hour: 'Dans une heure',
  today: 'Ce soir',
  tomorrow: 'Demain soir',
  date: 'Une autre date',
}
type End = keyof typeof ENDS

const pad = (n: number) => String(n).padStart(2, '0')
const dayOf = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

function endOfDay(day: Date): Date {
  return new Date(day.getFullYear(), day.getMonth(), day.getDate(), 23, 59)
}

function until(end: End, chosen: string): Date {
  const now = new Date()
  if (end === 'hour') return new Date(now.getTime() + 3_600_000)
  if (end === 'today') return endOfDay(now)
  if (end === 'tomorrow')
    return endOfDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1))
  return endOfDay(new Date(`${chosen}T00:00`))
}

/** « Absent jusqu'au… » : un texte court et une fin ; il s'efface seul. */
export default function StatusDialog({
  status,
  onClose,
  onChanged,
}: {
  status: PersonStatus | null
  onClose: () => void
  onChanged: () => void
}) {
  const [text, setText] = useState(status?.text ?? '')
  const [end, setEnd] = useState<End>('today')
  const [today] = useState(() => dayOf(new Date()))
  const [day, setDay] = useState(today)
  const [failure, setFailure] = useState<string | null>(null)

  async function run(action: () => Promise<unknown>) {
    setFailure(null)
    try {
      await action()
      onChanged()
      onClose()
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.reason
          ? error.reason
          : "Ce n'est pas passé. Réessayez dans un instant.",
      )
    }
  }

  return (
    <Dialog label="Mon statut" onClose={onClose} testId="status-dialog">
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          void run(() => setStatus(text, until(end, day).toISOString()))
        }}
      >
        <h2>Mon statut</h2>
        <p className="discreet">
          Il s'affiche à côté de votre nom dans la messagerie et disparaît seul. Jini n'en garde
          aucun historique.
        </p>
        <div className="chips">
          {IDEAS.map((idea) => (
            <button
              key={idea}
              type="button"
              className="chip"
              aria-pressed={text === idea}
              onClick={() => setText(idea)}
            >
              {idea}
            </button>
          ))}
        </div>
        <label>
          Statut
          <input
            required
            name="status-text"
            maxLength={80}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </label>
        <label>
          Jusqu'à
          <select
            name="status-end"
            value={end}
            onChange={(event) => setEnd(event.target.value as End)}
          >
            {Object.entries(ENDS).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {end === 'date' && (
          <label>
            Dernier jour
            <input
              required
              type="date"
              name="status-day"
              min={today}
              value={day}
              onChange={(event) => setDay(event.target.value)}
            />
          </label>
        )}
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <div className="actions">
          {status && (
            <button
              type="button"
              className="button secondary"
              onClick={() => void run(clearStatus)}
              data-testid="status-clear"
            >
              Retirer mon statut
            </button>
          )}
          <button type="submit" className="button" data-testid="status-save">
            Afficher
          </button>
        </div>
        {status && (
          <p className="discreet">
            Actuel : {status.text}, {formatUntil(status.until)}.
          </p>
        )}
      </form>
    </Dialog>
  )
}
