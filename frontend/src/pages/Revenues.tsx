import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  fetchAccount,
  fetchRevenues,
  NotSignedInError,
  recordRevenue,
  uploadFile,
  type RevenueItem,
  type RevenueView,
} from '../api'
import NewItem from '../components/NewItem'
import MonthLine from '../components/MonthLine'
import Help from '../components/Help'
import { formatXaf } from '../format'
import PageHeader from '../components/PageHeader'

// Recettes (SPEC §6.C) : chaque mois, la finance saisit le chiffre d'affaires, les levées et le
// reste. Rien ne s'efface : une erreur se corrige par une écriture liée qui dit pourquoi.

const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric', timeZone: 'UTC' })

const CATEGORY: Record<RevenueItem['category'], string> = {
  sales: "Chiffre d'affaires",
  funding_round: 'Levée de fonds',
  other: 'Autre',
}

function month(period: string): string {
  return MONTH.format(new Date(`${period}T00:00:00Z`))
}

function xaf(value: string): string {
  return formatXaf(value)
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'revenue_in_future') return 'Une recette ne porte pas sur un mois futur.'
    if (error.code === 'amount_invalid')
      return 'Montant positif ; une correction peut être négative.'
    if (error.code === 'file_not_found') return 'Justificatif introuvable : renvoyez-le.'
    if (error.status === 413) return 'Justificatif trop volumineux (20 Mo au plus).'
    if (error.status === 415) return 'Format refusé : PDF, JPG, PNG, HEIC, DOCX ou XLSX.'
    if (error.status === 403) return 'Seule la finance saisit les recettes.'
    if (error.status === 422)
      return 'Vérifiez les champs : un montant, un mois ou un texte est refusé.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: RevenueView; canRecord: boolean }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Revenues() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([fetchRevenues(controller.signal), fetchAccount(controller.signal)])
      .then(([view, account]) =>
        setState({
          type: 'ready',
          view,
          canRecord: account.permissions.includes('revenues.record'),
        }),
      )
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function submit(body: Record<string, unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await recordRevenue(body)
      const view = await fetchRevenues()
      setState((current) => (current.type === 'ready' ? { ...current, view } : current))
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Recettes"
        help={<Help section="recettes" />}
        lead="Ce qui rentre, et d’où."
        action={
          state.type === 'ready' &&
          state.canRecord && (
            <NewItem label="Nouvelle recette" testId="revenue-new" failure={failure}>
              {(closing) => (
                <RecordForm revenues={state.view.revenues} onSubmit={closing(submit)} />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Les recettes ne vous sont pas ouvertes.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="revenue-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <h2>Par mois</h2>
          <p>Ce qui est rentré chaque mois. Passez sur un mois pour le détail.</p>
          {state.view.months.length === 0 && <p>Aucune recette pour l'instant.</p>}
          {state.view.months.length > 0 && (
            <>
              <div className="panel">
                <MonthLine
                  label="Recettes par mois"
                  testId="revenue-columns"
                  income
                  rows={state.view.months.flatMap((m) => [
                    {
                      period: m.period,
                      type: "Chiffre d'affaires",
                      amount: Number(m.sales_xaf),
                    },
                    { period: m.period, type: 'Levées', amount: Number(m.funding_round_xaf) },
                    { period: m.period, type: 'Autres', amount: Number(m.other_xaf) },
                  ])}
                />
              </div>
              <Months months={state.view.months} />
            </>
          )}
          <h2>Écritures</h2>
          {state.view.revenues.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="revenues">
                {state.view.revenues.map((r) => (
                  <li key={r.id} data-testid="revenue">
                    <div className="record">
                      <span className="record-main">
                        <strong>
                          {r.corrects_id ? `Correction : ${r.description}` : r.description}
                        </strong>
                        <span>{CATEGORY[r.category]}</span>
                      </span>
                      <span className="record-date">{month(r.period)}</span>
                      <span className={r.has_file ? 'pill ok' : 'pill'}>
                        {r.has_file ? 'Justifié' : 'Sans justificatif'}
                      </span>
                      <span className="amount">
                        {xaf(r.amount_xaf)}
                        {r.currency !== 'XAF' && (
                          <small>
                            {r.amount_original} {r.currency}
                          </small>
                        )}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </main>
  )
}

// Levées et autres recettes n'ont leur colonne que si elles existent : pas de colonne de zéros.
function Months({ months }: { months: RevenueView['months'] }) {
  const funding = months.some((m) => Number(m.funding_round_xaf) !== 0)
  const other = months.some((m) => Number(m.other_xaf) !== 0)
  return (
    <div className="table-wrap">
      <table className="table" data-testid="revenue-months">
        <thead>
          <tr>
            <th>Mois</th>
            <th className="number">Chiffre d'affaires</th>
            {funding && <th className="number">Levées</th>}
            {other && <th className="number">Autres</th>}
          </tr>
        </thead>
        <tbody>
          {months.map((m) => (
            <tr key={m.period}>
              <td>{month(m.period)}</td>
              <td className="number">{xaf(m.sales_xaf)}</td>
              {funding && <td className="number">{xaf(m.funding_round_xaf)}</td>}
              {other && <td className="number">{xaf(m.other_xaf)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function RecordForm({
  revenues,
  onSubmit,
}: {
  revenues: RevenueItem[]
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  // Par défaut, le mois écoulé (saisie mensuelle).
  const previous = () => {
    const today = new Date()
    const date = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth() - 1, 1))
    return date.toISOString().slice(0, 7)
  }
  const initial = () => ({
    period: previous(),
    category: 'sales',
    amount: '',
    currency: 'XAF',
    description: '',
    corrects_id: '',
  })
  const [form, setForm] = useState(initial)
  const [file, setFile] = useState<File | null>(null)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const body: Record<string, unknown> = {
      period: form.period,
      category: form.category,
      amount: form.amount.replace(/\s/g, '').replace(',', '.'),
      currency: form.currency,
      description: form.description,
    }
    if (form.corrects_id) body.corrects_id = form.corrects_id
    try {
      if (file) body.file_id = (await uploadFile(file)).id
    } catch {
      return
    }
    if (await onSubmit(body)) {
      setForm(initial())
      setFile(null)
    }
  }

  return (
    <form className="form" onSubmit={submit} data-testid="revenue-record">
      <h2>Saisir une recette</h2>
      <label>
        Mois
        <input
          type="month"
          required
          value={form.period}
          onChange={(e) => set('period')(e.target.value)}
          name="period"
        />
      </label>
      <label>
        Catégorie
        <select value={form.category} onChange={(e) => set('category')(e.target.value)}>
          <option value="sales">Chiffre d'affaires</option>
          <option value="funding_round">Levée de fonds</option>
          <option value="other">Autre</option>
        </select>
      </label>
      <label>
        Montant
        <input
          required
          inputMode="decimal"
          pattern="-?[0-9 ]+([.,][0-9]{1,2})?"
          title="Un nombre, par exemple 25 000"
          value={form.amount}
          onChange={(e) => set('amount')(e.target.value)}
          name="amount"
        />
      </label>
      <label>
        Devise
        <select value={form.currency} onChange={(e) => set('currency')(e.target.value)}>
          <option value="XAF">XAF</option>
          <option value="EUR">EUR</option>
        </select>
      </label>
      <label>
        Description
        <input
          required
          minLength={3}
          maxLength={500}
          value={form.description}
          onChange={(e) => set('description')(e.target.value)}
          name="description"
        />
      </label>
      {revenues.length > 0 && (
        <label>
          Corrige une écriture (facultatif ; la description dit pourquoi)
          <select value={form.corrects_id} onChange={(e) => set('corrects_id')(e.target.value)}>
            <option value="">Aucune</option>
            {revenues
              .filter((r) => !r.corrects_id)
              .map((r) => (
                <option key={r.id} value={r.id}>
                  {month(r.period)} · {CATEGORY[r.category]} · {xaf(r.amount_xaf)}
                </option>
              ))}
          </select>
        </label>
      )}
      <label>
        Justificatif
        <input
          type="file"
          accept="image/*,.pdf,.docx,.xlsx"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
      </label>
      <button type="submit" className="button">
        Enregistrer
      </button>
    </form>
  )
}
