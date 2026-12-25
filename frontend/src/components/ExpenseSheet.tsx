import { useState, type ReactNode } from 'react'

import {
  addExpenseFiles,
  cancelExpense,
  decideExpense,
  payExpense,
  uploadFile,
  withdrawExpense,
  type ExpenseItem,
} from '../api'
import { MEANS, type Means } from '../expenseRequests'
import { expenseState } from '../expenseState'
import { formatDay, formatOriginal, formatXaf } from '../format'
import ShareButton from '../messaging/ShareButton'
import { CorrectionActions, CorrectionHistory } from './Corrections'
import Dialog from './Dialog'
import Receipts from './Receipts'
import ReasonForm from './ReasonForm'
import Settle from './Settle'

type Run = (action: () => Promise<unknown>) => Promise<boolean>

/** Tout ce qu'il y a à savoir d'une dépense, ses justificatifs, et le geste attendu en bas. */
export default function ExpenseSheet({
  expense: e,
  run,
  failure,
  onClose,
  onRequest,
  payout,
}: {
  expense: ExpenseItem
  run: Run
  failure: string | null
  onClose: () => void
  /** Versement d'une demande : y aller. */
  onRequest?: () => void
  // Moyen de remboursement de l'auteur (finance seule).
  payout: ReactNode
}) {
  const [refusing, setRefusing] = useState(false)
  const [withdrawing, setWithdrawing] = useState(false)
  const stopped = e.status === 'rejected' || e.status === 'cancelled'
  const state = expenseState(e)
  const unpaid = !stopped && e.payment_status !== 'paid' && e.payment_status !== 'cancelled'
  const correctable = e.can_correct || e.corrections.some((c) => c.can_decide)
  const author = e.mine ? 'Vous' : e.author
  const facts: [string, string | null][] = [
    ['Pourquoi', e.rationale],
    ['Date', formatDay(e.spent_on)],
    ['Montant payé', e.currency === 'XAF' ? null : formatOriginal(e.amount_original, e.currency)],
    ['Montant avant correction', e.initial_xaf && formatXaf(e.initial_xaf)],
    ['Demandée par', author],
    ['Catégorie', e.category],
    ['Pôle', e.department],
    ['Payée par', e.paid_by === 'employee' ? `${author}, à rembourser` : "L'entreprise"],
    ['Suite', state.detail ?? null],
    ['Motif du refus', e.rejection_reason],
    ['Payée le', e.paid_on ? formatDay(e.paid_on) : null],
    ['Moyen', e.means ? (MEANS[e.means as Means] ?? null) : null],
    ['Budget', e.over_budget ? 'Au-delà du budget du mois : le Président valide aussi' : null],
    ['Annulée car', e.cancel_reason],
  ]

  async function addFiles(files: File[]): Promise<boolean> {
    return run(async () =>
      addExpenseFiles(e.id, await Promise.all(files.map(async (f) => (await uploadFile(f)).id))),
    )
  }

  return (
    <Dialog label={e.description} variant="panel" onClose={onClose} testId="expense-sheet">
      <div className="sheet">
        <div className="sheet-body">
          <h2>{e.description}</h2>
          <p className="sheet-amount">{formatXaf(e.amount_xaf)}</p>
          <span className={`pill ${state.tone}`}>{state.label}</span>
          {failure && <p role="alert">{failure}</p>}
          <dl className="details">
            {facts.map(
              ([label, value]) =>
                value && (
                  <div key={label} className="fact">
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ),
            )}
            {e.due_on && unpaid && (
              <div className="fact">
                <dt>À payer avant</dt>
                <dd data-testid="expense-due">le {formatDay(e.due_on)}</dd>
              </div>
            )}
          </dl>
          {onRequest && (
            <button
              type="button"
              className="link-button"
              onClick={onRequest}
              data-testid="expense-request"
            >
              Voir la demande de dépense
            </button>
          )}
          <CorrectionHistory expense={e} />
          <Receipts
            module="expenses"
            id={e.id}
            count={e.files}
            onAdd={e.mine && !stopped ? addFiles : undefined}
          />
          {payout}
          <ShareButton kind="expense" id={e.id} />
        </div>
        {(e.can_decide || e.can_settle || e.can_withdraw || correctable) && (
          <div className="sheet-actions">
            {e.can_decide && !refusing && (
              <div className="actions">
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setRefusing(true)}
                  data-testid="expense-reject"
                >
                  Refuser
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={() => void run(() => decideExpense(e.id, 'approve'))}
                  data-testid="expense-approve"
                >
                  Valider
                </button>
              </div>
            )}
            {e.can_decide && refusing && (
              <ReasonForm
                label="Pourquoi refuser"
                name="reason"
                submit="Confirmer le refus"
                testId="expense-reject-confirm"
                onBack={() => setRefusing(false)}
                onSubmit={(reason) => run(() => decideExpense(e.id, 'reject', reason))}
              />
            )}
            {e.can_withdraw && !withdrawing && (
              <div className="actions">
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setWithdrawing(true)}
                  data-testid="expense-withdraw"
                >
                  Annuler ma dépense
                </button>
              </div>
            )}
            {e.can_withdraw && withdrawing && (
              <ReasonForm
                label="Pourquoi annuler"
                name="reason"
                submit="Confirmer l'annulation"
                testId="expense-withdraw-confirm"
                onBack={() => setWithdrawing(false)}
                onSubmit={(reason) => run(() => withdrawExpense(e.id, reason))}
              />
            )}
            {e.can_settle && (
              <Settle
                onPay={(paidOn, reference, means) =>
                  run(() => payExpense(e.id, paidOn, reference, means))
                }
                onCancel={(why) => run(() => cancelExpense(e.id, why))}
              />
            )}
            {correctable && <CorrectionActions expense={e} run={run} />}
          </div>
        )}
      </div>
    </Dialog>
  )
}
