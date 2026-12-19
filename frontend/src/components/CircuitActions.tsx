import { useState } from 'react'

import ReasonForm from './ReasonForm'

type Refusal = 'reject' | 'oppose'

/** Gestes d'un circuit (SPEC §5), au bas d'une fiche : valider, ou refuser et s'opposer avec un motif. */
export default function CircuitActions({
  canValidate,
  canOppose,
  testId,
  onAct,
}: {
  canValidate: boolean
  canOppose: boolean
  testId: string
  onAct: (action: 'validate' | Refusal, reason?: string) => Promise<boolean>
}) {
  const [asking, setAsking] = useState<Refusal | null>(null)
  if (asking)
    return (
      <ReasonForm
        key={asking}
        label={asking === 'reject' ? 'Pourquoi refuser ?' : 'Pourquoi vous opposer ?'}
        name="reason"
        submit={asking === 'reject' ? 'Refuser' : "S'opposer"}
        testId={`${testId}-confirm`}
        onBack={() => setAsking(null)}
        onSubmit={(reason) => onAct(asking, reason)}
      />
    )
  return (
    <div className="actions">
      {canOppose && (
        <button
          type="button"
          className="button secondary"
          data-testid={`${testId}-oppose`}
          onClick={() => setAsking('oppose')}
        >
          S'opposer
        </button>
      )}
      {canValidate && (
        <>
          <button
            type="button"
            className="button secondary"
            data-testid={`${testId}-reject`}
            onClick={() => setAsking('reject')}
          >
            Refuser
          </button>
          <button
            type="button"
            className="button"
            data-testid={`${testId}-validate`}
            onClick={() => void onAct('validate')}
          >
            Valider
          </button>
        </>
      )}
    </div>
  )
}
