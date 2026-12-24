import { useState } from 'react'

import { approveExpenses, type ExpenseItem, type Selection } from '../api'
import { expenseFailure } from '../expenseState'
import { formatXaf } from '../format'
import Dialog from './Dialog'
import { FormFoot } from './Fields'

// Au plus, d'une seule fois : la limite du serveur.
const AT_MOST = 50

/** Valider plusieurs dépenses d'un seul geste (ADR-0062), sous le seuil de double validation : un
 * récapitulatif d'abord, puis ce que le serveur a refusé, avec sa raison. */
export default function ExpenseSelection({
  expenses,
  picked,
  onPick,
  run,
}: {
  expenses: ExpenseItem[]
  picked: string[]
  onPick: (ids: string[]) => void
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  // Ce qui est envoyé reste à l'écran, même quand la liste derrière se met à jour.
  const [asked, setAsked] = useState<ExpenseItem[] | null>(null)
  const [result, setResult] = useState<Selection | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const candidates = expenses.filter((e) => e.can_group).slice(0, AT_MOST)
  // Seulement ce qui est encore à valider, et affiché ici.
  const chosen = candidates.filter((e) => picked.includes(e.id))
  if (candidates.length < 2 && !asked) return null

  async function send(items: ExpenseItem[]) {
    setBusy(true)
    setFailure(null)
    let done: Selection | null = null
    await run(async () => {
      try {
        done = await approveExpenses(items.map((e) => e.id))
      } catch (error) {
        setFailure(expenseFailure(error))
      }
    })
    setBusy(false)
    if (!done) return
    onPick([])
    if ((done as Selection).refused.length === 0) close()
    else setResult(done)
  }
  function close() {
    setAsked(null)
    setResult(null)
    setFailure(null)
  }
  const nameOf = (id: string) => asked?.find((e) => e.id === id)?.description ?? 'Dépense'
  const total = (items: ExpenseItem[]) =>
    formatXaf(items.reduce((sum, e) => sum + Number(e.amount_xaf), 0))
  const every = chosen.length === candidates.length

  return (
    <>
      {candidates.length > 1 && (
        <div className="selection-bar" data-testid="selection-bar">
          <button
            type="button"
            className="link-button"
            onClick={() => onPick(every ? [] : candidates.map((e) => e.id))}
            data-testid="selection-all"
          >
            {every ? 'Tout décocher' : 'Tout cocher'}
          </button>
          <button
            type="button"
            className="button"
            disabled={chosen.length === 0}
            onClick={() => setAsked(chosen)}
            data-testid="selection-approve"
          >
            Valider la sélection ({chosen.length})
          </button>
        </div>
      )}
      {asked && (
        <Dialog label="Valider la sélection" onClose={close} testId="selection-recap">
          {result ? (
            <div className="form">
              <h2>
                {result.approved.length > 1
                  ? `${result.approved.length} dépenses validées`
                  : `${result.approved.length} dépense validée`}
              </h2>
              <p>
                {result.refused.length > 1
                  ? "Celles-ci n'ont pas pu l'être :"
                  : "Celle-ci n'a pas pu l'être :"}
              </p>
              <ul className="selection-list">
                {result.refused.map((r) => (
                  <li key={r.id} data-testid="selection-refused">
                    <strong>{nameOf(r.id)}</strong>
                    <small>{r.reason}</small>
                  </li>
                ))}
              </ul>
              <button type="button" className="button" onClick={close}>
                Fermer
              </button>
            </div>
          ) : (
            <form
              className="form"
              onSubmit={(event) => {
                event.preventDefault()
                void send(asked)
              }}
            >
              <h2>
                {asked.length > 1 ? `Valider ${asked.length} dépenses` : 'Valider une dépense'}
              </h2>
              <p className="sheet-amount" data-testid="selection-total">
                {total(asked)}
              </p>
              <ul className="selection-list">
                {asked.map((e) => (
                  <li key={e.id}>
                    <strong>{e.description}</strong>
                    <small>
                      {e.author}, {e.department}
                      {e.files === 0 && ' · sans justificatif'}
                    </small>
                    <span className="amount">{formatXaf(e.amount_xaf)}</span>
                  </li>
                ))}
              </ul>
              {failure && (
                <p role="alert" className="notice">
                  {failure}
                </p>
              )}
              <FormFoot
                outcome="Chaque dépense garde sa propre trace dans l'historique."
                submit={asked.length > 1 ? 'Tout valider' : 'Valider'}
                busy={busy}
                testId="selection-confirm"
              />
            </form>
          )}
        </Dialog>
      )}
    </>
  )
}
