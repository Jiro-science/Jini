import { useState } from 'react'

/** « Pourquoi » obligatoire avant un geste qui compte (refuser, annuler). */
export default function ReasonForm({
  label,
  name,
  submit,
  testId,
  onBack,
  onSubmit,
}: {
  label: string
  name: string
  submit: string
  testId: string
  onBack: () => void
  onSubmit: (reason: string) => Promise<boolean>
}) {
  const [reason, setReason] = useState('')
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault()
        void onSubmit(reason).then((ok) => ok && onBack())
      }}
    >
      <label>
        {label}
        <input
          required
          minLength={3}
          maxLength={500}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          name={name}
        />
      </label>
      <div className="actions">
        <button type="button" className="button secondary" onClick={onBack}>
          Revenir
        </button>
        <button type="submit" className="button" data-testid={testId}>
          {submit}
        </button>
      </div>
    </form>
  )
}
