import { useState } from 'react'

import { decideExpense, fetchReceipts, type TodoTask } from '../api'
import { actOnRequest, requestFailure, requestPath } from '../expenseRequests'
import { expenseFailure } from '../expenseState'
import { formatXaf } from '../format'
import { cardPath } from '../messaging/share'
import Dialog from './Dialog'
import Icon from './Icon'
import ReasonForm from './ReasonForm'
import Receipts from './Receipts'
import { useReceipt } from './useReceipt'

/** Une dépense à valider, sur place (ADR-0062) : qui, quoi, combien, pôle et justificatif. La
 * ligne ouvre le détail ; « Refuser » demande pourquoi (RG-11). */
export default function DecideExpense({
  task,
  outcome,
  onDecided,
}: {
  task: TodoTask
  /** Déjà décidée ici : la ligne dit le résultat, sans bouton. */
  outcome?: string
  onDecided: (outcome: string) => void
}) {
  const [refusing, setRefusing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  const { expense: e, resource_id: id } = task
  if (!e || !id) return null
  const asked = task.kind === 'expense_request_validate'

  async function decide(action: 'approve' | 'reject', reason?: string): Promise<boolean> {
    if (!id) return false
    setBusy(true)
    setFailure(null)
    try {
      if (asked) await actOnRequest(id, action, reason === undefined ? {} : { reason })
      else await decideExpense(id, action, reason)
      onDecided(action === 'approve' ? 'Validée' : 'Refusée')
      return true
    } catch (error) {
      setFailure(asked ? requestFailure(error) : expenseFailure(error))
      return false
    } finally {
      setBusy(false)
    }
  }

  return (
    <li className="decide" data-testid="todo-task" data-kind={task.kind} data-count={1}>
      <a href={asked ? requestPath(id) : cardPath('expense', id)} data-testid="decide-open">
        <span className="tile attente">
          <Icon name="clock" />
        </span>
        <span className="row-title">
          {asked && 'Demande : '}
          {e.description}
        </span>
        <span className="due">{[e.author, e.department].filter(Boolean).join(', ')}</span>
        <strong className="amount">{formatXaf(e.amount_xaf)}</strong>
      </a>
      {failure && (
        <p role="alert" className="notice">
          {failure}
        </p>
      )}
      {outcome ? (
        <p role="status" className="decide-actions" data-testid="decide-outcome">
          <span className={`pill ${outcome === 'Validée' ? 'ok' : 'ko'}`}>{outcome}</span>
        </p>
      ) : refusing ? (
        <ReasonForm
          label="Pourquoi refuser"
          name="reason"
          submit="Confirmer le refus"
          testId="decide-reject-confirm"
          onBack={() => setRefusing(false)}
          onSubmit={(reason) => decide('reject', reason)}
        />
      ) : (
        <div className="decide-actions">
          <ReceiptPeek id={id} count={e.files} asked={asked} />
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => setRefusing(true)}
            data-testid="decide-reject"
          >
            Refuser
          </button>
          <button
            type="button"
            className="button"
            disabled={busy}
            onClick={() => void decide('approve')}
            data-testid="decide-approve"
          >
            Valider
          </button>
        </div>
      )}
    </li>
  )
}

/** Le justificatif d'un toucher : ouvert aussitôt s'il est seul, sinon la liste. */
function ReceiptPeek({ id, count, asked }: { id: string; count: number; asked: boolean }) {
  const module = asked ? 'expense-requests' : 'expenses'
  const [listing, setListing] = useState(false)
  const receipt = useReceipt(module, id)
  if (count === 0)
    return <span className="missing">{asked ? 'Sans devis' : 'Sans justificatif'}</span>

  async function look() {
    if (count > 1) return setListing(true)
    try {
      const [only] = await fetchReceipts(module, id)
      if (only) await receipt.open(only)
    } catch {
      receipt.fail()
    }
  }

  return (
    <>
      <button
        type="button"
        className="link-button"
        onClick={() => void look()}
        data-testid="decide-receipt"
      >
        <Icon name="clip" />{' '}
        {asked ? 'Devis' : count > 1 ? `${count} justificatifs` : 'Justificatif'}
      </button>
      {receipt.failed && <span role="alert">Justificatif indisponible.</span>}
      {receipt.viewer}
      {listing && (
        <Dialog label="Justificatifs" onClose={() => setListing(false)}>
          <Receipts module={module} id={id} count={count} />
        </Dialog>
      )}
    </>
  )
}
