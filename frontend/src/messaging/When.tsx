import { useState } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import { formatDate } from './dates'
import { moments, toField } from './moments'

const YEAR = 366 * 86_400_000

/** Choisir un jour et une heure : quelques moments en un geste, ou un autre. */
export default function When({
  title,
  help,
  submit,
  testId,
  initial,
  onChoose,
  onClose,
}: {
  title: string
  help: string
  submit: string
  testId: string
  initial?: string
  onChoose: (at: Date) => Promise<unknown>
  onClose: () => void
}) {
  const [now] = useState(() => new Date())
  const [other, setOther] = useState(() =>
    toField(initial ? new Date(initial) : new Date(now.getTime() + 3_600_000)),
  )
  const [failure, setFailure] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function choose(at: Date) {
    if (saving) return
    setFailure(null)
    setSaving(true)
    try {
      await onChoose(at)
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.reason
          ? error.reason
          : "Ce n'est pas passé. Réessayez dans un instant.",
      )
      setSaving(false)
    }
  }

  return (
    <Dialog label={title} onClose={onClose} testId={testId}>
      <form
        className="form when"
        onSubmit={(event) => {
          event.preventDefault()
          void choose(new Date(other))
        }}
      >
        <h2>{title}</h2>
        <p className="discreet">{help}</p>
        {moments(now).map((moment) => (
          <button
            key={moment.key}
            type="button"
            className="when-choice"
            disabled={saving}
            onClick={() => void choose(moment.at)}
            data-testid={`when-${moment.key}`}
          >
            <span>{moment.label}</span>
            <small>{formatDate(moment.at.toISOString())}</small>
          </button>
        ))}
        <label>
          Un autre moment
          <input
            required
            type="datetime-local"
            name="when"
            min={toField(now)}
            max={toField(new Date(now.getTime() + YEAR))}
            value={other}
            onChange={(event) => setOther(event.target.value)}
          />
        </label>
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <div className="actions">
          <button type="submit" className="button" disabled={saving} data-testid="when-submit">
            {submit}
          </button>
        </div>
      </form>
    </Dialog>
  )
}
