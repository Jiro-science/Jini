import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  fetchBudgetHistory,
  fetchBudgets,
  NotSignedInError,
  recordBudget,
  type BudgetLine,
  type BudgetView,
  type PastBudget,
} from '../api'
import DayLine from '../components/DayLine'
import Dialog from '../components/Dialog'
import { AmountField, FormFoot, ShortChoice } from '../components/Fields'
import Filters from '../components/Filters'
import Help from '../components/Help'
import Icon from '../components/Icon'
import Meter from '../components/Meter'
import MonthLine from '../components/MonthLine'
import PageHeader from '../components/PageHeader'
import { MonthPicker, PeriodChoice } from '../components/Period'
import { Facts } from '../components/Totals'
import { formatDay, formatMonth, formatXaf, isoToday, monthAfter, monthName, of } from '../format'
import { daysIn } from '../months'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Budgets mensuels par pôle (SPEC §6.C) : budget et dépenses approuvées, d'un mois ou de tous,
// avec une alerte à 80 % puis au dépassement. La finance et le Président fixent les budgets ; un
// responsable voit ses pôles. Un nouveau budget remplace le précédent sans l'effacer.

const LEVEL: Record<BudgetLine['level'], { label: string; tone: string }> = {
  none: { label: 'Pas de budget', tone: '' },
  ok: { label: 'Dans le budget', tone: 'ok' },
  warning: { label: '80 % atteints', tone: 'attente' },
  over: { label: 'Budget dépassé', tone: 'ko' },
}
/** Au-delà, les pôles les moins consommés attendent derrière un bouton. */
const ROWS = 8

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'Seuls la finance et le Président fixent les budgets.'
    if (error.status === 422) return 'Vérifiez les champs : un montant ou un pourquoi manque.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type Row = {
  id: string
  name: string
  budget: number | null
  spent: number
  /** Accordé, pas encore payé ; seulement pour un mois choisi. */
  engaged: number
  level: BudgetLine['level']
}

function share(row: Row): number | null {
  return row.budget ? ((row.spent + row.engaged) / row.budget) * 100 : null
}

/** Du plus consommé au moins consommé ; sans budget à la fin. */
function ranked(rows: Row[]): Row[] {
  return rows.toSorted(
    (a, b) => (share(b) ?? -1) - (share(a) ?? -1) || a.name.localeCompare(b.name, 'fr'),
  )
}

/** Un pôle sur tous ses mois : seuls ceux qui ont un budget se comparent à lui. */
function allMonths(past: PastBudget[]): Row[] {
  const rows = new Map<string, Row>()
  for (const p of past) {
    const row = rows.get(p.department_id) ?? {
      id: p.department_id,
      name: p.department,
      budget: null,
      spent: 0,
      engaged: 0,
      level: 'none' as const,
    }
    if (p.budget_xaf !== null) {
      row.budget = (row.budget ?? 0) + Number(p.budget_xaf)
      row.spent += Number(p.spent_xaf)
      row.level = row.spent > row.budget ? 'over' : 'ok'
    }
    rows.set(p.department_id, row)
  }
  return [...rows.values()]
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: BudgetView }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Budgets() {
  const [state, setState] = useState<State>({ type: 'loading' })
  // `null` : tous les mois. Au départ, le mois en cours.
  const [month, setMonth] = useState<string | null>(() => isoToday().slice(0, 7))
  const [past, setPast] = useState<PastBudget[] | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  // Fenêtre « Fixer un budget », ouverte sur un pôle.
  const [setting, setSetting] = useState<string | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const refused = (error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
      else setState({ type: 'error' })
    }
    if (month)
      show(
        () => fetchBudgets(`${month}-01`, controller.signal),
        (view) => setState({ type: 'ready', view }),
      ).catch(refused)
    else show(() => fetchBudgetHistory(controller.signal), setPast).catch(refused)
    return () => controller.abort()
  }, [month, version])

  async function submit(body: Record<string, unknown>): Promise<void> {
    setFailure(null)
    try {
      await recordBudget(body)
      setSetting(null)
      setVersion((v) => v + 1)
    } catch (error) {
      setFailure(message(error))
    }
  }

  const view = state.type === 'ready' ? state.view : null
  const set = (department: string) => {
    setFailure(null)
    setSetting(department)
  }
  return (
    <main className="page">
      <PageHeader
        title="Budgets des pôles"
        help={<Help section="budgets" />}
        lead="Ce que chaque pôle peut dépenser."
        action={
          view?.can_manage &&
          view.lines.length > 0 && (
            <button
              type="button"
              className="button"
              onClick={() => set(view.lines[0]?.department_id ?? '')}
              data-testid="budget-new"
            >
              <Icon name="plus" />
              Fixer un budget
            </button>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Les budgets ne vous sont pas ouverts.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {view && (
        <>
          <PeriodChoice
            month={month}
            onChange={setMonth}
            start={isoToday().slice(0, 7)}
            // Un budget se prépare à l'avance.
            max={monthAfter(isoToday().slice(0, 7), 12)}
            testId="budget-period"
          />
          <Consumption
            month={month}
            view={view}
            past={past}
            onSet={view.can_manage ? set : undefined}
          />
        </>
      )}
      {view && setting !== null && (
        <Dialog label="Fixer un budget" onClose={() => setSetting(null)}>
          {failure && (
            <p role="alert" className="notice" data-testid="budget-error">
              {failure}
            </p>
          )}
          <BudgetForm
            view={view}
            department={setting}
            month={month ?? isoToday().slice(0, 7)}
            onSubmit={submit}
          />
        </Dialog>
      )}
    </main>
  )
}

function Consumption({
  month,
  view,
  past,
  onSet,
}: {
  month: string | null
  view: BudgetView
  past: PastBudget[] | null
  onSet?: (department: string) => void
}) {
  const [chosen, setChosen] = useState('all')
  const [every, setEvery] = useState(false)
  if (!month && !past) return <Waiting />
  // Le mois demandé arrive : les chiffres du précédent ne portent pas son nom.
  if (month && !view.month.startsWith(month)) return <Waiting />
  const rows = ranked(
    month
      ? view.lines.map((l) => ({
          id: l.department_id,
          name: l.department,
          budget: l.budget_xaf === null ? null : Number(l.budget_xaf),
          spent: Number(l.spent_xaf),
          engaged: Number(l.engaged_xaf ?? 0),
          level: l.level,
        }))
      : allMonths(past ?? []),
  )
  if (rows.length === 0)
    return <p>{month ? 'Aucun pôle à afficher.' : 'Aucun budget fixé pour le moment.'}</p>
  const budgeted = rows.filter((r) => r.budget !== null)
  const picked = budgeted.find((r) => r.id === chosen)
  const inside = picked ? [picked] : budgeted
  const ids = new Set(inside.map((r) => r.id))
  const budget = inside.reduce((sum, r) => sum + (r.budget ?? 0), 0)
  const spent = inside.reduce((sum, r) => sum + r.spent, 0)
  // Promis par une demande accordée, pas encore payé : déjà retiré de ce qui reste.
  const engaged = inside.reduce((sum, r) => sum + r.engaged, 0)
  const left = budget - spent - engaged
  const months = [...new Set((past ?? []).map((p) => p.month.slice(0, 7)))]
  const span = months.length === 1 ? '1 mois' : `${months.length} mois`
  const used = budget > 0 ? `${Math.round((spent / budget) * 100)} % du budget` : undefined
  const shown = every ? rows : rows.slice(0, ROWS)
  const compared = (past ?? []).filter((p) => ids.has(p.department_id) && p.budget_xaf !== null)
  const limits = new Map<string, number>()
  for (const p of compared) {
    const key = p.month.slice(0, 7)
    limits.set(key, (limits.get(key) ?? 0) + Number(p.budget_xaf))
  }
  const [firstMonth] = months
  return (
    <>
      {budgeted.length > 0 && (
        <section className="panel">
          <h2>
            {month
              ? formatMonth(month)
              : `Tous les mois${firstMonth ? `, depuis ${formatMonth(firstMonth).toLowerCase()}` : ''}`}
          </h2>
          {budgeted.length > 1 && (
            <Filters
              choices={[
                { key: 'all', label: 'Tous les pôles' },
                ...budgeted.map((r) => ({ key: r.id, label: r.name })),
              ]}
              value={picked ? chosen : 'all'}
              onChoose={setChosen}
              others="autres pôles"
              label="Choisir un pôle"
              testId="budget-departments"
            />
          )}
          <Facts
            testId="budget-totals"
            facts={[
              {
                label: month
                  ? `Budget${picked ? '' : ' total'} ${of(monthName(month))}`
                  : `Budget${picked ? '' : ' total'}, ${span}`,
                value: formatXaf(budget),
                note: picked
                  ? picked.name
                  : `${budgeted.length} pôle${budgeted.length > 1 ? 's' : ''} sur ${rows.length} ${budgeted.length > 1 ? 'ont' : 'a'} un budget`,
              },
              { label: 'Dépensé', value: formatXaf(spent), note: used },
              ...(engaged > 0
                ? [{ label: 'Engagé', value: formatXaf(engaged), note: 'accordé, pas encore payé' }]
                : []),
              left < 0
                ? { label: 'Dépassement', value: formatXaf(-left) }
                : {
                    label: 'Reste',
                    value: formatXaf(left),
                    note: month
                      ? `jusqu'au ${formatDay(`${month}-${daysIn(month)}`)}`
                      : 'non dépensés sur la période',
                  },
            ]}
          />
          {month ? (
            <>
              <h3>Jour par jour</h3>
              <p className="discreet">
                Le total consommé depuis le 1er {monthName(month)}, face au budget du mois.
              </p>
              <DayLine
                month={month}
                label={`Budget consommé en ${monthName(month)}, jour par jour`}
                cumulative
                limit={{ label: 'Budget du mois', amount: budget }}
                series={[
                  {
                    label: 'Consommé',
                    tone: 'spending',
                    rows: view.lines
                      .filter((l) => ids.has(l.department_id))
                      .flatMap((l) =>
                        l.days.map((d) => ({ day: d.day, amount: Number(d.amount_xaf) })),
                      ),
                  },
                ]}
                testId="budget-days"
              />
            </>
          ) : (
            <>
              <h3>Consommé chaque mois</h3>
              <MonthLine
                label="Budget consommé par mois"
                limits={{ label: 'Budget du mois', months: limits }}
                rows={compared.map((p) => ({
                  period: p.month,
                  type: p.department,
                  amount: Number(p.spent_xaf),
                }))}
                testId="budget-months"
              />
            </>
          )}
        </section>
      )}
      <div className="table-wrap">
        <table className="table budget-table" data-testid="budgets">
          <thead>
            <tr>
              <th>Pôle</th>
              <th className="number">Budget{month ? '' : `, ${span}`}</th>
              <th className="number">Dépensé</th>
              {month && <th className="number">Engagé</th>}
              {month && <th className="number">Reste</th>}
              <th className="bar-column">Consommé</th>
              <th>État</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr
                key={row.id}
                data-testid="budget-line"
                data-level={row.level}
                data-mine={row.id === picked?.id}
              >
                <td>{row.name}</td>
                <td className="number" data-label="Budget">
                  {row.budget === null ? '—' : formatXaf(row.budget)}
                </td>
                <td className="number" data-label="Dépensé">
                  {formatXaf(row.spent)}
                </td>
                {month && (
                  <td className="number" data-label="Engagé">
                    {formatXaf(row.engaged)}
                  </td>
                )}
                {month && (
                  <td className="number" data-label="Reste">
                    {row.budget === null ? '—' : formatXaf(row.budget - row.spent - row.engaged)}
                  </td>
                )}
                <td className="bar-column">
                  {row.budget ? (
                    <Meter
                      value={share(row) ?? 0}
                      label={`Budget consommé, ${row.name}`}
                      tone={
                        row.level === 'over'
                          ? 'ko'
                          : row.level === 'warning'
                            ? 'attente'
                            : undefined
                      }
                      testId="budget-percent"
                    />
                  ) : (
                    '—'
                  )}
                </td>
                <td>
                  <span className={`pill ${LEVEL[row.level].tone}`}>{LEVEL[row.level].label}</span>
                  {row.level === 'none' && onSet && (
                    <button
                      type="button"
                      className="link-button"
                      aria-label={`Fixer un budget pour ${row.name}`}
                      onClick={() => onSet(row.id)}
                      data-testid="budget-set"
                    >
                      Fixer
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > ROWS && !every && (
        <button
          type="button"
          className="button secondary more"
          onClick={() => setEvery(true)}
          data-testid="budget-more"
        >
          Afficher les {rows.length - ROWS} autres
        </button>
      )}
      {!month && (
        <p className="discreet">
          Un mois sans budget n'est pas compté : ses dépenses ne se comparent à rien.
        </p>
      )}
    </>
  )
}

function BudgetForm({
  view,
  department: initial,
  month: start,
  onSubmit,
}: {
  view: BudgetView
  department: string
  month: string
  onSubmit: (body: Record<string, unknown>) => Promise<void>
}) {
  const [department, setDepartment] = useState(initial)
  const [month, setMonth] = useState(start)
  const [amount, setAmount] = useState('')
  const [rationale, setRationale] = useState('')
  const [sending, setSending] = useState(false)
  // Le budget actuel n'est connu que pour le mois chargé.
  const line = view.lines.find((l) => l.department_id === department)
  const current = view.month.startsWith(month) ? line?.budget_xaf : null

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSending(true)
    await onSubmit({
      department_id: department,
      month: `${month}-01`,
      amount_xaf: amount.replace(/\s/g, ''),
      rationale,
    })
    setSending(false)
  }

  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="budget-form">
      <h2>Fixer un budget</h2>
      <AmountField
        label="Budget du mois"
        name="amount"
        integer
        value={amount}
        onChange={setAmount}
        hint={current && `Aujourd'hui : ${formatXaf(current)}`}
      />
      <ShortChoice
        legend="Pôle"
        name="department"
        value={department}
        onChange={setDepartment}
        options={view.lines.map((l) => ({ value: l.department_id, label: l.department }))}
      />
      <div className="field-row">
        <span>Mois</span>
        <MonthPicker
          value={month}
          onChange={setMonth}
          max={monthAfter(isoToday().slice(0, 7), 12)}
          testId="budget-month"
        />
      </div>
      <label>
        Pourquoi
        <input
          required
          minLength={3}
          maxLength={500}
          placeholder="Ex. : deux véhicules de plus à entretenir"
          value={rationale}
          onChange={(e) => setRationale(e.target.value)}
          name="rationale"
        />
      </label>
      <FormFoot
        outcome={
          current
            ? "Ce budget remplacera l'actuel, qui reste dans l'historique."
            : 'Les dépenses approuvées du mois se compareront à ce budget.'
        }
        submit="Fixer le budget"
        busy={sending}
        testId="budget-submit"
      />
    </form>
  )
}
