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
import Bars from '../components/Bars'
import { useKeptState } from '../navigation'
import { AmountField, Choice, FormFoot, Optional } from '../components/Fields'
import FileDrop from '../components/FileDrop'
import Filters from '../components/Filters'
import NewItem from '../components/NewItem'
import MonthLine from '../components/MonthLine'
import Help from '../components/Help'
import { MonthPicker, PeriodChoice } from '../components/Period'
import { MoreButton } from '../components/ListTools'
import { AllMonths, OneMonth } from '../components/Totals'
import { counted } from '../filters'
import { formatMonth, formatOriginal, formatXaf, isoToday, monthAfter, of } from '../format'
import { matches } from '../matches'
import PageHeader from '../components/PageHeader'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Recettes (SPEC §6.C) : chaque mois, la finance saisit le chiffre d'affaires, les levées et le
// reste. Rien ne s'efface : une erreur se corrige par une écriture liée qui dit pourquoi.

const CATEGORY: Record<RevenueItem['category'], string> = {
  sales: "Chiffre d'affaires",
  funding_round: 'Levée de fonds',
  other: 'Autre',
}

function month(period: string): string {
  return formatMonth(period.slice(0, 7))
}

function xaf(value: string): string {
  return formatXaf(value)
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'revenue_in_future') return 'Une recette ne porte pas sur un mois futur.'
    if (error.code === 'amount_invalid')
      return 'Montant positif ; une correction peut être négative.'
    if (error.code === 'revenue_category_fixed')
      return 'Une correction garde la catégorie d’origine.'
    if (error.code === 'file_not_found') return 'Justificatif introuvable : renvoyez-le.'
    if (error.status === 413) return 'Justificatif trop volumineux (20 Mo au plus).'
    if (error.status === 415) return 'Format refusé : PDF, JPG, PNG, HEIC, DOCX ou XLSX.'
    if (error.status === 403) return 'Seule la finance saisit les recettes.'
    if (error.status === 422)
      return 'Vérifiez les champs : un montant, un mois ou un texte est refusé.'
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
  const [period, setPeriod] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => Promise.all([fetchRevenues(controller.signal), fetchAccount(controller.signal)]),
      ([view, account]) =>
        setState({
          type: 'ready',
          view,
          canRecord: account.permissions.includes('revenues.record'),
        }),
    ).catch((error: unknown) => {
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
            <NewItem
              label="Nouvelle recette"
              testId="revenue-new"
              done="La recette est bien enregistrée."
              failure={failure}
            >
              {(closing) => (
                <RecordForm
                  revenues={state.view.revenues}
                  month={period}
                  onSubmit={closing(submit)}
                />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Les recettes ne vous sont pas ouvertes.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="revenue-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && <Ready view={state.view} period={period} setPeriod={setPeriod} />}
    </main>
  )
}

const PAGE = 12

// Les recettes se saisissent au mois : sur un seul mois, une courbe jour par jour ne dirait
// rien. On montre la part de chaque type, de la plus grande à la plus petite.
function MonthSplit({ view, month: period }: { view: RevenueView; month: string }) {
  const m = view.months.find((x) => x.period.startsWith(period))
  const rows = [
    { key: 'sales', label: CATEGORY.sales, amount: Number(m?.sales_xaf ?? 0) },
    {
      key: 'funding_round',
      label: CATEGORY.funding_round,
      amount: Number(m?.funding_round_xaf ?? 0),
    },
    { key: 'other', label: CATEGORY.other, amount: Number(m?.other_xaf ?? 0) },
  ]
    .filter((r) => r.amount > 0)
    .sort((x, y) => y.amount - x.amount)
  const total = rows.reduce((sum, r) => sum + r.amount, 0)
  if (rows.length === 0) return <p data-testid="revenue-split">Aucune recette ce mois-ci.</p>
  return (
    <Bars
      tone="green"
      testId="revenue-split"
      rows={rows.map((r) => {
        const part = total > 0 ? r.amount / total : 0
        const percent = part > 0 && part < 0.01 ? 'moins de 1' : Math.round(part * 100)
        return {
          key: r.key,
          label: r.label,
          value: `${formatXaf(r.amount)}${rows.length > 1 ? `, ${percent} %` : ''}`,
          part,
        }
      })}
    />
  )
}

function Ready({
  view,
  period,
  setPeriod,
}: {
  view: RevenueView
  period: string | null
  setPeriod: (month: string | null) => void
}) {
  const [search, setSearch] = useState('')
  const [only, setOnly] = useState<RevenueItem['category'] | 'all'>('all')
  const [shown, setShown] = useKeptState('shown', PAGE)
  if (view.months.length === 0) return <p>Aucune recette pour l'instant.</p>
  const rows = view.months.flatMap((m) => [
    { period: m.period, type: CATEGORY.sales, amount: Number(m.sales_xaf) },
    { period: m.period, type: 'Levées', amount: Number(m.funding_round_xaf) },
    { period: m.period, type: 'Autres', amount: Number(m.other_xaf) },
  ])
  const inside = view.revenues.filter((r) => !period || r.period.startsWith(period))
  const found = inside
    .filter((r) => only === 'all' || r.category === only)
    .filter((r) => matches(`${r.description} ${CATEGORY[r.category]} ${month(r.period)}`, search))
  const last = isoToday().slice(0, 7)
  return (
    <>
      <PeriodChoice
        month={period}
        onChange={(next) => (setPeriod(next), setShown(PAGE))}
        start={last}
        max={last}
        testId="revenue-period"
      />
      <section className="panel">
        <h2>{period ? formatMonth(period) : 'Tous les mois'}</h2>
        {period ? (
          <>
            <OneMonth
              // Les totaux viennent des mois ; le nombre de lignes, des écritures.
              rows={rows}
              count={inside.length}
              month={period}
              unit="Écritures"
              income
              testId="revenue-month"
            />
            <h3>Répartition du mois</h3>
            <p className="discreet">Les recettes sont saisies une fois par mois.</p>
            <MonthSplit view={view} month={period} />
          </>
        ) : (
          <>
            <AllMonths rows={rows} testId="revenue-all" />
            {view.months.length > 1 && (
              <MonthLine label="Recettes par mois" testId="revenue-columns" income rows={rows} />
            )}
          </>
        )}
      </section>
      <section className="panel">
        <h2>{period ? `Écritures ${of(formatMonth(period).toLowerCase())}` : 'Écritures'}</h2>
        <Filters
          search={search}
          onSearch={(value) => (setSearch(value), setShown(PAGE))}
          placeholder="Chercher une écriture"
          label="Filtrer les écritures"
          choices={counted(inside, 'Tout', [
            { key: 'sales', label: CATEGORY.sales, keeps: (r) => r.category === 'sales' },
            {
              key: 'funding_round',
              label: CATEGORY.funding_round,
              keeps: (r) => r.category === 'funding_round',
            },
            { key: 'other', label: CATEGORY.other, keeps: (r) => r.category === 'other' },
          ])}
          value={only}
          onChoose={(key) => (setOnly(key), setShown(PAGE))}
          testId="revenue-filters"
        />
        {found.length === 0 && <p>Aucune écriture.</p>}
        <ul className="records" data-testid="revenues">
          {found.slice(0, shown).map((r) => (
            <li key={r.id} data-testid="revenue">
              <div className="record">
                <span className="record-main">
                  <strong>{r.corrects_id ? `Correction : ${r.description}` : r.description}</strong>
                  <span>{CATEGORY[r.category]}</span>
                </span>
                <span className="record-date">{month(r.period)}</span>
                <span className={r.has_file ? 'pill ok' : 'pill'}>
                  {r.has_file ? 'Justifié' : 'Sans justificatif'}
                </span>
                <span className="amount">
                  {xaf(r.amount_xaf)}
                  {r.currency !== 'XAF' && (
                    <small>{formatOriginal(r.amount_original, r.currency)}</small>
                  )}
                </span>
              </div>
            </li>
          ))}
        </ul>
        <MoreButton left={found.length - shown} onMore={() => setShown(shown + PAGE)} />
      </section>
    </>
  )
}

function RecordForm({
  revenues,
  month: seen,
  onSubmit,
}: {
  revenues: RevenueItem[]
  /** Le mois affiché derrière : c'est celui qu'on veut compléter. */
  month: string | null
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  // Par défaut, le mois affiché, sinon le mois écoulé (saisie mensuelle).
  const [thisMonth] = useState(() => isoToday().slice(0, 7))
  const initial = () => ({
    period: seen ?? monthAfter(thisMonth, -1),
    category: 'sales',
    amount: '',
    currency: 'XAF',
    description: '',
    corrects_id: '',
  })
  const [form, setForm] = useState(initial)
  const [file, setFile] = useState<File | null>(null)
  const [sending, setSending] = useState(false)
  const [refused, setRefused] = useState(false)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })

  const corrected = revenues.find((r) => r.id === form.corrects_id)

  async function submit(event: FormEvent) {
    event.preventDefault()
    const body: Record<string, unknown> = {
      period: form.period,
      category: corrected?.category ?? form.category,
      amount: form.amount.replace(/\s/g, '').replace(',', '.'),
      currency: form.currency,
      description: form.description,
    }
    if (form.corrects_id) body.corrects_id = form.corrects_id
    setSending(true)
    try {
      if (file) body.file_id = (await uploadFile(file)).id
      if (await onSubmit(body)) {
        setForm(initial())
        setFile(null)
      }
    } catch {
      setRefused(true)
    } finally {
      setSending(false)
    }
  }

  return (
    <form className="form" onSubmit={submit} data-testid="revenue-record">
      <h2>Nouvelle recette</h2>
      <AmountField
        label="Montant reçu"
        name="amount"
        negative={form.corrects_id !== ''}
        value={form.amount}
        onChange={set('amount')}
        currency={form.currency}
        onCurrency={set('currency')}
        hint={form.corrects_id && 'Négatif pour diminuer l’écriture corrigée.'}
      />
      {!corrected && (
        <div className="field-row">
          <span>Mois</span>
          <MonthPicker
            value={form.period}
            onChange={set('period')}
            max={thisMonth}
            testId="revenue-month-choice"
          />
        </div>
      )}
      {corrected ? (
        <p className="hint" data-testid="revenue-category-kept">
          Catégorie : <strong>{CATEGORY[corrected.category]}</strong>, comme la recette corrigée.
          Pour en changer, corrigez-la jusqu'à zéro, puis saisissez une nouvelle recette.
        </p>
      ) : (
        <Choice
          legend="Catégorie"
          name="category"
          value={form.category}
          onChange={set('category')}
          options={Object.entries(CATEGORY).map(([value, label]) => ({ value, label }))}
        />
      )}
      <label>
        Description
        <input
          required
          minLength={3}
          maxLength={500}
          placeholder="Ex. : commissions sur les courses"
          value={form.description}
          onChange={(e) => set('description')(e.target.value)}
          name="description"
        />
      </label>
      <FileDrop
        label="Joindre le justificatif"
        files={file ? [file] : []}
        onFiles={(files) => setFile(files[0] ?? null)}
        testId="revenue-file"
      />
      {revenues.length > 0 && (
        <Optional label="Corriger une écriture" testId="revenue-correct">
          <label>
            Écriture corrigée (la description dit pourquoi)
            <select
              value={form.corrects_id}
              onChange={(e) => set('corrects_id')(e.target.value)}
              name="corrects_id"
            >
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
        </Optional>
      )}
      {refused && <p role="alert">Le justificatif n'est pas passé. Essayez un autre fichier.</p>}
      <FormFoot
        outcome={
          corrected
            ? 'Comptée dans le mois de la recette corrigée ou, s’il est clos, dans le premier mois ouvert.'
            : `Comptée dans les recettes ${of(formatMonth(form.period).toLowerCase())}.`
        }
        submit="Enregistrer la recette"
        busy={sending}
        testId="revenue-save"
      />
    </form>
  )
}
