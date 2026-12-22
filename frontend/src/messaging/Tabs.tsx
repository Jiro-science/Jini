import { useCallback, useEffect, useState } from 'react'

import {
  fetchBudgets,
  fetchExpenses,
  fetchVault,
  type BudgetView,
  type ExpenseItem,
  type VaultDocument,
} from '../api'
import ExpenseSheet from '../components/ExpenseSheet'
import Meter from '../components/Meter'
import { RecordRow } from '../components/Records'
import { expenseFailure, expenseState } from '../expenseState'
import { formatDay, formatMonth, formatXaf } from '../format'
import { VAULT_LABELS } from '../labels'
import type { Tab } from './api'
import { cardPath } from './share'

// Onglets de Jini dans le canal d'un pôle (RG-40). Chaque onglet relit la route de son module, avec
// les droits de la personne : rien ne passe par la messagerie.

type Loaded<T> = { type: 'loading' } | { type: 'error' } | { type: 'ready'; value: T }

function useLoaded<T>(read: (signal?: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<Loaded<T>>({ type: 'loading' })
  useEffect(() => {
    const controller = new AbortController()
    read(controller.signal).then(
      (value) => setState({ type: 'ready', value }),
      () => !controller.signal.aborted && setState({ type: 'error' }),
    )
    return () => controller.abort()
  }, [read])
  const reload = async () => setState({ type: 'ready', value: await read() })
  return [state, reload] as const
}

function Waiting({ state }: { state: { type: string } }) {
  if (state.type === 'loading') return <p role="status">Chargement…</p>
  return <p role="alert">Cet onglet ne répond pas. Réessayez dans un instant.</p>
}

export default function DepartmentTab({ tab, department }: { tab: Tab; department: string }) {
  return (
    <div className="thread-tab" data-testid={`tab-${tab}-content`}>
      {tab === 'budget' && <Budget department={department} />}
      {tab === 'expenses' && <ToValidate department={department} />}
      {tab === 'documents' && <Documents department={department} />}
    </div>
  )
}

const readBudget = (signal?: AbortSignal) => fetchBudgets(undefined, signal)

function Budget({ department }: { department: string }) {
  const [state] = useLoaded<BudgetView>(readBudget)
  if (state.type !== 'ready') return <Waiting state={state} />
  const line = state.value.lines.find((l) => l.department_id === department)
  const budget = Number(line?.budget_xaf ?? 0)
  const spent = Number(line?.spent_xaf ?? 0)
  return (
    <>
      <h2>Budget du mois</h2>
      <p className="discreet">{formatMonth(state.value.month.slice(0, 7))}</p>
      {budget > 0 ? (
        <>
          <p>
            <strong>{formatXaf(String(spent))}</strong> dépensés sur {formatXaf(String(budget))}
          </p>
          <Meter
            value={(spent / budget) * 100}
            label="Budget consommé"
            tone={line?.level === 'over' ? 'ko' : line?.level === 'warning' ? 'attente' : undefined}
          />
          <p>
            {spent <= budget
              ? `Il reste ${formatXaf(String(budget - spent))}.`
              : `Budget dépassé de ${formatXaf(String(spent - budget))}.`}
          </p>
        </>
      ) : (
        <p>
          Aucun budget fixé pour ce mois. Dépensé : <strong>{formatXaf(String(spent))}</strong>
        </p>
      )}
      <a href="/budgets">Voir les budgets</a>
    </>
  )
}

function ToValidate({ department }: { department: string }) {
  const read = useCallback(
    (signal?: AbortSignal) =>
      fetchExpenses(signal, department).then((view) => view.expenses.filter((e) => e.can_decide)),
    [department],
  )
  const [state, reload] = useLoaded<ExpenseItem[]>(read)
  const [openId, setOpenId] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  if (state.type !== 'ready') return <Waiting state={state} />
  const opened = state.value.find((e) => e.id === openId)

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      await reload()
      return true
    } catch (error) {
      setFailure(expenseFailure(error))
      return false
    }
  }

  return (
    <>
      <h2>Dépenses à valider</h2>
      {state.value.length === 0 && <p>Rien à valider pour ce pôle.</p>}
      <ul className="records">
        {state.value.map((e) => (
          <RecordRow
            key={e.id}
            testId="tab-expense"
            title={e.description}
            note={e.author}
            date={formatDay(e.spent_on)}
            status={expenseState(e)}
            amount={formatXaf(e.amount_xaf)}
            onOpen={() => {
              setFailure(null)
              setOpenId(e.id)
            }}
          />
        ))}
      </ul>
      <a href="/expenses">Voir toutes les dépenses</a>
      {opened && (
        <ExpenseSheet
          key={opened.id}
          expense={opened}
          run={run}
          failure={failure}
          onClose={() => setOpenId(null)}
          payout={null}
        />
      )}
    </>
  )
}

function Documents({ department }: { department: string }) {
  const read = useCallback(
    (signal?: AbortSignal) => fetchVault(signal, department).then((view) => view.documents),
    [department],
  )
  const [state] = useLoaded<VaultDocument[]>(read)
  if (state.type !== 'ready') return <Waiting state={state} />
  return (
    <>
      <h2>Documents du pôle</h2>
      {state.value.length === 0 && <p>Aucun document partagé avec ce pôle.</p>}
      <ul className="records">
        {state.value.map((doc) => (
          <li key={doc.id} data-testid="tab-document">
            <a className="record" href={cardPath('document', doc.id)}>
              <span className="record-main">
                <strong>{doc.title}</strong>
                <span>{VAULT_LABELS[doc.category] ?? doc.category}</span>
              </span>
              {doc.expires_on && (
                <span className="record-date">jusqu'au {formatDay(doc.expires_on)}</span>
              )}
            </a>
          </li>
        ))}
      </ul>
      <a href="/coffre-fort">Ouvrir le coffre-fort</a>
    </>
  )
}
