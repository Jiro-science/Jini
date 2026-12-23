import { useState } from 'react'

import { decideCorrection, proposeCorrection, type ExpenseItem } from '../api'
import { formatLongDay, formatXaf } from '../format'
import ReasonForm from './ReasonForm'

type Run = (action: () => Promise<unknown>) => Promise<boolean>
type Item = ExpenseItem['corrections'][number]

const STATUS: Record<Item['status'], string> = {
  proposed: 'Attend le Président',
  approved: 'Validée',
  rejected: 'Refusée',
  blocked: 'Bloquée : personne ne peut la valider, une alerte a été envoyée',
}

const signed = (value: string) => `${Number(value) > 0 ? '+' : ''}${formatXaf(value)}`

/** Corrections d'une dépense payée : la dépense reste, chaque différence a son pourquoi. */
export function CorrectionHistory({ expense: e }: { expense: ExpenseItem }) {
  if (e.corrections.length === 0) return null
  return (
    <section data-testid="expense-corrections">
      <h3>Corrections</h3>
      <ul className="history">
        {e.corrections.map((c) => (
          <li key={c.id} data-status={c.status}>
            <strong>
              {signed(c.difference_xaf)} · {STATUS[c.status]}
            </strong>
            <small>{c.rationale}</small>
            <small>
              {c.by}, le {formatLongDay(c.at.slice(0, 10))}
            </small>
            {c.rejection_reason && <small>Refusée car : {c.rejection_reason}</small>}
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Le geste attendu : la finance propose le montant exact, le Président valide ou refuse. */
export function CorrectionActions({ expense: e, run }: { expense: ExpenseItem; run: Run }) {
  const [mode, setMode] = useState<'idle' | 'propose' | 'refuse'>('idle')
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  const waiting = e.corrections.find((c) => c.can_decide)

  if (waiting && mode === 'refuse')
    return (
      <ReasonForm
        label="Pourquoi refuser la correction"
        name="correction_reason"
        submit="Confirmer le refus"
        testId="correction-reject-confirm"
        onBack={() => setMode('idle')}
        onSubmit={(why) => run(() => decideCorrection(e.id, waiting.id, 'reject', why))}
      />
    )
  if (waiting)
    return (
      <>
        <p>
          Montant corrigé :{' '}
          <strong>{formatXaf(Number(e.amount_xaf) + Number(waiting.difference_xaf))}</strong> au
          lieu de {formatXaf(e.amount_xaf)}.
        </p>
        <div className="actions">
          <button
            type="button"
            className="button secondary"
            onClick={() => setMode('refuse')}
            data-testid="correction-reject"
          >
            Refuser
          </button>
          <button
            type="button"
            className="button"
            onClick={() => void run(() => decideCorrection(e.id, waiting.id, 'approve'))}
            data-testid="correction-approve"
          >
            Valider la correction
          </button>
        </div>
      </>
    )
  if (!e.can_correct) return null
  if (mode !== 'propose')
    return (
      <div className="actions">
        <button
          type="button"
          className="button secondary"
          onClick={() => setMode('propose')}
          data-testid="expense-correct"
        >
          Corriger le montant
        </button>
      </div>
    )
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault()
        void run(() => proposeCorrection(e.id, amount.replace(/\s/g, ''), reason)).then((ok) => {
          if (!ok) return
          setMode('idle')
          setAmount('')
          setReason('')
        })
      }}
    >
      <label>
        Montant exact (XAF)
        <input
          required
          autoFocus
          inputMode="numeric"
          pattern="[0-9 ]+"
          title="Un nombre entier, par exemple 25 000"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          name="exact_amount"
        />
      </label>
      <label>
        Pourquoi
        <input
          required
          minLength={3}
          maxLength={500}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          name="correction_rationale"
        />
      </label>
      <p className="discreet">Le Président valide. La dépense payée reste dans l'historique.</p>
      <div className="actions">
        <button type="button" className="button secondary" onClick={() => setMode('idle')}>
          Revenir
        </button>
        <button type="submit" className="button" data-testid="expense-correct-confirm">
          Proposer la correction
        </button>
      </div>
    </form>
  )
}
