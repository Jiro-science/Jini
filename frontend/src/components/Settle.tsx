import { useState } from 'react'

import ReasonForm from './ReasonForm'

function today(): string {
  return new Date().toISOString().slice(0, 10)
}

/** Finance : marquer payée, ou annuler le paiement avec un pourquoi. */
export default function Settle({
  onPay,
  onCancel,
}: {
  onPay: (paidOn: string, reference: string) => Promise<boolean>
  onCancel: (reason: string) => Promise<boolean>
}) {
  const [mode, setMode] = useState<'idle' | 'pay' | 'cancel'>('idle')
  const [paidOn, setPaidOn] = useState(today)
  const [reference, setReference] = useState('')
  if (mode === 'cancel')
    return (
      <ReasonForm
        label="Pourquoi annuler"
        name="cancel_reason"
        submit="Confirmer l'annulation"
        testId="expense-cancel-confirm"
        onBack={() => setMode('idle')}
        onSubmit={onCancel}
      />
    )
  if (mode === 'pay')
    return (
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          void onPay(paidOn, reference.trim()).then((ok) => ok && setMode('idle'))
        }}
      >
        <label>
          Payée le
          <input
            type="date"
            required
            max={today()}
            value={paidOn}
            onChange={(event) => setPaidOn(event.target.value)}
            name="paid_on"
          />
        </label>
        <label>
          Référence du virement ou du reçu (facultatif, jamais un RIB)
          <input
            maxLength={100}
            value={reference}
            onChange={(event) => setReference(event.target.value)}
            name="reference"
          />
        </label>
        <div className="actions">
          <button type="button" className="button secondary" onClick={() => setMode('idle')}>
            Revenir
          </button>
          <button type="submit" className="button" data-testid="expense-pay-confirm">
            Confirmer
          </button>
        </div>
      </form>
    )
  return (
    <div className="actions">
      <button
        type="button"
        className="button secondary"
        onClick={() => setMode('cancel')}
        data-testid="expense-cancel"
      >
        Annuler le paiement
      </button>
      <button
        type="button"
        className="button"
        onClick={() => setMode('pay')}
        data-testid="expense-pay"
      >
        Marquer payée
      </button>
    </div>
  )
}
