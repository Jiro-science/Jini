import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  fetchBudgets,
  NotSignedInError,
  recordBudget,
  type BudgetLine,
  type BudgetView,
} from '../api'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import Meter from '../components/Meter'
import { formatXaf } from '../format'
import PageHeader from '../components/PageHeader'

// Budgets mensuels par pôle (SPEC §6.C) : budget du mois et dépenses approuvées du mois, avec
// une alerte à 80 % puis au dépassement. La finance et le Président fixent les budgets ; un
// responsable voit ses pôles. Un nouveau budget remplace le précédent sans l'effacer.

const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric', timeZone: 'UTC' })

const LEVEL: Record<BudgetLine['level'], string> = {
  none: 'Pas de budget',
  ok: 'Dans le budget',
  warning: '80 % atteints',
  over: 'Budget dépassé',
}

function percent(line: BudgetLine): string {
  if (!line.budget_xaf || Number(line.budget_xaf) === 0) return '—'
  return `${Math.round((Number(line.spent_xaf) / Number(line.budget_xaf)) * 100)} %`
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'Seuls la finance et le Président fixent les budgets.'
    if (error.status === 422) return 'Vérifiez les champs : un montant ou un pourquoi manque.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: BudgetView }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Budgets() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [month, setMonth] = useState('')
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchBudgets(month ? `${month}-01` : undefined, controller.signal)
      .then((view) => setState({ type: 'ready', view }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [month])

  async function submit(body: Record<string, unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await recordBudget(body)
      setState({ type: 'ready', view: await fetchBudgets(String(body.month)) })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Budgets des pôles"
        help={<Help section="budgets" />}
        lead="Ce que chaque pôle peut dépenser."
        action={
          state.type === 'ready' &&
          state.view.can_manage && (
            <NewItem label="Fixer un budget" testId="budget-new" failure={failure}>
              {(closing) => <BudgetForm view={state.view} onSubmit={closing(submit)} />}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Les budgets ne vous sont pas ouverts.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="budget-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <label className="form">
            Mois
            <input
              type="month"
              value={month || state.view.month.slice(0, 7)}
              onChange={(e) => setMonth(e.target.value)}
              name="month"
            />
          </label>
          <h2>{MONTH.format(new Date(`${state.view.month}T00:00:00Z`))}</h2>
          {state.view.lines.length === 0 && <p>Aucun pôle à afficher.</p>}
          {state.view.lines.length > 0 && (
            <div className="table-wrap">
              <table className="table" data-testid="budgets">
                <thead>
                  <tr>
                    <th>Pôle</th>
                    <th className="number">Budget</th>
                    <th className="number">Réel (approuvé)</th>
                    <th className="bar-column">Consommé</th>
                    <th>État</th>
                  </tr>
                </thead>
                <tbody>
                  {state.view.lines.map((line) => (
                    <tr key={line.department_id} data-testid="budget-line" data-level={line.level}>
                      <td>{line.department}</td>
                      <td className="number">
                        {line.budget_xaf ? formatXaf(line.budget_xaf) : '—'}
                      </td>
                      <td className="number">{formatXaf(line.spent_xaf)}</td>
                      <td className="bar-column">
                        {line.budget_xaf && Number(line.budget_xaf) > 0 ? (
                          <Meter
                            value={(Number(line.spent_xaf) / Number(line.budget_xaf)) * 100}
                            label={`Budget consommé, ${line.department}`}
                            tone={
                              line.level === 'over'
                                ? 'ko'
                                : line.level === 'warning'
                                  ? 'attente'
                                  : undefined
                            }
                            testId="budget-percent"
                          />
                        ) : (
                          percent(line)
                        )}
                      </td>
                      <td>{LEVEL[line.level]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </main>
  )
}

function BudgetForm({
  view,
  onSubmit,
}: {
  view: BudgetView
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [department, setDepartment] = useState(view.lines[0]?.department_id ?? '')
  const [amount, setAmount] = useState('')
  const [rationale, setRationale] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    const ok = await onSubmit({
      department_id: department,
      month: view.month,
      amount_xaf: amount.replace(/\s/g, ''),
      rationale,
    })
    if (ok) {
      setAmount('')
      setRationale('')
    }
  }

  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="budget-form">
      <h2>Fixer un budget pour ce mois</h2>
      <label>
        Pôle
        <select
          value={department}
          onChange={(e) => setDepartment(e.target.value)}
          name="department"
        >
          {view.lines.map((line) => (
            <option key={line.department_id} value={line.department_id}>
              {line.department}
            </option>
          ))}
        </select>
      </label>
      <label>
        Montant (XAF)
        <input
          required
          inputMode="numeric"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          name="amount"
        />
      </label>
      <label>
        Pourquoi
        <input
          required
          minLength={3}
          maxLength={500}
          value={rationale}
          onChange={(e) => setRationale(e.target.value)}
          name="rationale"
        />
      </label>
      <button type="submit" className="button" data-testid="budget-submit">
        Enregistrer le budget
      </button>
    </form>
  )
}
