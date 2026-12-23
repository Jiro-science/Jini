import { useState } from 'react'

import { isoToday } from '../format'
import { FormFoot, Optional, RecentDay } from './Fields'
import ReasonForm from './ReasonForm'

/** Finance : marquer payée, ou annuler le paiement avec un pourquoi. */
export default function Settle({
  onPay,
  onCancel,
}: {
  onPay: (paidOn: string, reference: string) => Promise<boolean>
  onCancel: (reason: string) => Promise<boolean>
}) {
  const [mode, setMode] = useState<'idle' | 'pay' | 'cancel'>('idle')
  const [paidOn, setPaidOn] = useState(isoToday)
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
        <RecentDay
          label="Payée le"
          name="paid_on"
          value={paidOn}
          onChange={setPaidOn}
          max={isoToday()}
        />
        <Optional
          label="Ajouter la référence du virement ou du reçu"
          testId="expense-pay-reference"
        >
          <label>
            Référence, jamais un RIB
            <input
              maxLength={100}
              value={reference}
              onChange={(event) => setReference(event.target.value)}
              name="reference"
            />
          </label>
        </Optional>
        <FormFoot submit="Confirmer le paiement" testId="expense-pay-confirm">
          <button type="button" className="button secondary" onClick={() => setMode('idle')}>
            Revenir
          </button>
        </FormFoot>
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
        Ne pas payer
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
