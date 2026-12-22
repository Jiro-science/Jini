import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  createExpenseCategory,
  fetchExpensePayout,
  type Payout,
  fetchExpenses,
  fetchExpenseSummary,
  NotSignedInError,
  submitExpense,
  uploadFile,
  type ExpenseItem,
  type ExpenseSummary,
  type ExpenseView,
} from '../api'
import ExpenseStatus from '../components/ExpenseStatus'
import ExpenseSheet from '../components/ExpenseSheet'
import FileDrop from '../components/FileDrop'
import MonthLine from '../components/MonthLine'
import Help from '../components/Help'
import NewItem from '../components/NewItem'
import KeyFigure from '../components/KeyFigure'
import PageHeader from '../components/PageHeader'
import { idInAddress } from '../messaging/share'
import { formatDay, formatLongDay, formatXaf, latestFirst } from '../format'

// Dépenses (SPEC §6.C, circuit §5.3). Saisie plus rapide qu'un message : pôle et date
// pré-remplis, photo du justificatif prise directement sur le téléphone. Valider ou refuser
// (motif obligatoire) n'apparaît que pour le valideur attendu ; le serveur reste seul juge.

// Lignes affichées d'abord dans l'historique ; la recherche apparaît au-delà de ce nombre.
const SHORT_LIST = 8
const PAGE_SIZE = 25

// Ce qui attend un geste de la personne : décider, payer, ou fournir un justificatif.
function needsMe(e: ExpenseItem): boolean {
  return e.can_decide || e.can_settle || (e.mine && e.files === 0 && e.status !== 'rejected')
}

function matches(e: ExpenseItem, search: string): boolean {
  const text = [e.description, e.rationale, e.category, e.department, e.author, e.amount_xaf]
  return text.join(' ').toLocaleLowerCase('fr').includes(search.trim().toLocaleLowerCase('fr'))
}

function today(): string {
  return new Date().toISOString().slice(0, 10)
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'department_refused') return 'Vous ne saisissez que pour votre pôle.'
    if (error.code === 'expense_in_future') return 'Une dépense ne peut pas être datée du futur.'
    if (error.code === 'file_not_found') return 'Justificatif introuvable : renvoyez-le.'
    if (error.code === 'category_exists') return 'Cette catégorie existe déjà.'
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'expense_paid_on_future')
      return 'La date de paiement ne peut pas être dans le futur.'
    if (error.status === 409)
      return 'Paiement déjà réglé : une erreur se corrige par une écriture liée.'
    if (error.status === 413) return 'Justificatif trop volumineux (20 Mo au plus).'
    if (error.status === 415) return 'Format refusé : PDF, JPG, PNG, HEIC, DOCX ou XLSX.'
    if (error.status === 403) return "Cette action n'est pas ouverte pour vous."
    if (error.status === 422) return 'Vérifiez les champs : un texte est trop court ou vide.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: ExpenseView }
  | { type: 'signed-out' }
  | { type: 'summary'; summary: ExpenseSummary }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Expenses() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchExpenses(controller.signal)
      .then((view) => setState({ type: 'ready', view }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 403)
          // Associé extérieur : totaux et grosses dépenses seulement (RG-17).
          fetchExpenseSummary(controller.signal)
            .then((summary) => setState({ type: 'summary', summary }))
            .catch(() => setState({ type: 'forbidden' }))
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      setState({ type: 'ready', view: await fetchExpenses() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      {state.type !== 'ready' && <PageHeader title="Dépenses" help={<Help section="depenses" />} />}
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Les dépenses ne vous sont pas ouvertes.</p>}
      {state.type === 'summary' && <Summary summary={state.summary} />}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && <Ready view={state.view} run={run} failure={failure} />}
    </main>
  )
}

type Run = (action: () => Promise<unknown>) => Promise<boolean>

// Ordre de lecture : saisir, ce qui attend la personne, puis l'historique.
function Ready({ view, run, failure }: { view: ExpenseView; run: Run; failure: string | null }) {
  const canSubmit = view.departments.length > 0 && view.categories.length > 0
  const [openId, setOpenId] = useState(idInAddress)
  const opened = view.expenses.find((e) => e.id === openId)
  const [search, setSearch] = useState('')
  const [shown, setShown] = useState(PAGE_SIZE)
  const [filter, setFilter] = useState<Filter>(fromAddress)
  const waiting = view.expenses.filter(needsMe)
  // Sans tri : ce qui attend la personne à part, puis l'historique. Avec : une seule liste.
  const past = latestFirst(
    view.expenses.filter((e) => (filter === 'all' ? !needsMe(e) : FILTERS[filter].keeps(e))),
  )
  const choose = (next: Filter) => {
    setFilter(next)
    setSearch('')
    setShown(PAGE_SIZE)
  }
  const found = past.filter((e) => matches(e, search))
  return (
    <>
      <PageHeader
        title="Dépenses"
        help={<Help section="depenses" />}
        lead={waitingLead(waiting.length)}
        action={
          canSubmit && (
            <NewItem
              label="Nouvelle dépense"
              testId="expense-new"
              failure={failure}
              initiallyOpen={window.location.hash === '#nouvelle'}
            >
              {(closing) => (
                <SubmitForm
                  view={view}
                  onSubmit={closing((body: Record<string, unknown>) =>
                    run(() => submitExpense(body)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
      {failure && (
        <p role="alert" data-testid="expense-error">
          {failure}
        </p>
      )}
      <Figures expenses={view.expenses} filter={filter} onFilter={choose} />
      <Chips expenses={view.expenses} filter={filter} onFilter={choose} />
      {view.departments.length > 0 && view.categories.length === 0 && (
        <p>Aucune catégorie de dépense : la finance doit en créer une d'abord.</p>
      )}
      {view.expenses.length === 0 && <p>Aucune dépense pour l'instant.</p>}
      {filter === 'all' && waiting.length > 0 && (
        <section className="panel">
          <h2>À traiter</h2>
          <ExpenseRows expenses={waiting} onOpen={setOpenId} testId="expenses-waiting" />
        </section>
      )}
      {filter === 'all' && <Trend expenses={view.expenses} />}
      {filter !== 'all' && past.length === 0 && <p>Plus rien dans cette liste.</p>}
      {past.length > 0 && (
        <section className="panel">
          <div className="section-head">
            <h2>{filter === 'all' ? 'Historique' : FILTERS[filter].label}</h2>
            {past.length > SHORT_LIST && (
              <input
                type="search"
                placeholder="Motif, personne, catégorie…"
                aria-label="Rechercher une dépense"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value)
                  setShown(PAGE_SIZE)
                }}
                data-testid="expense-search"
              />
            )}
          </div>
          {found.length === 0 && <p>Aucune dépense ne correspond à « {search} ».</p>}
          <ExpenseRows expenses={found.slice(0, shown)} onOpen={setOpenId} testId="expenses" />
          {found.length > shown && (
            <button
              type="button"
              className="button secondary"
              onClick={() => setShown(shown + PAGE_SIZE)}
            >
              Afficher la suite ({found.length - shown})
            </button>
          )}
        </section>
      )}
      {opened && (
        <ExpenseSheet
          key={opened.id}
          expense={opened}
          run={run}
          failure={failure}
          onClose={() => setOpenId(null)}
          payout={
            opened.can_settle && opened.paid_by === 'employee' && <Reimbursement id={opened.id} />
          }
        />
      )}
      {view.can_manage_categories && (
        <details className="disclosure">
          <summary>Gérer les catégories</summary>
          <p>
            {view.categories.length > 0
              ? `Catégories actuelles : ${view.categories.map((c) => c.name).join(', ')}.`
              : 'Aucune catégorie pour le moment.'}
          </p>
          <CategoryForm onSubmit={(name) => run(() => createExpenseCategory(name))} />
        </details>
      )}
    </>
  )
}

function waitingLead(count: number): string {
  if (count === 0) return "Rien n'attend votre réponse."
  return count === 1
    ? 'Une dépense attend un geste de votre part.'
    : `${count} dépenses attendent un geste de votre part.`
}

// Les états d'une dépense : chaque carte du haut et chaque bouton de tri montre la même liste.
const FILTERS = {
  all: { label: 'Toutes', keeps: () => true },
  decide: {
    label: 'À valider',
    keeps: (e: ExpenseItem) => e.status === 'submitted' || e.status === 'partially_approved',
  },
  pay: { label: 'À payer', keeps: (e: ExpenseItem) => e.payment_status === 'to_pay' },
  late: { label: 'En retard', keeps: (e: ExpenseItem) => e.payment_status === 'overdue' },
  paid: { label: 'Payées', keeps: (e: ExpenseItem) => e.payment_status === 'paid' },
  month: {
    label: 'Payées ce mois-ci',
    keeps: (e: ExpenseItem) => e.paid_on?.startsWith(today().slice(0, 7)) === true,
  },
  rejected: { label: 'Refusées', keeps: (e: ExpenseItem) => e.status === 'rejected' },
}
type Filter = keyof typeof FILTERS
const CHIPS: Filter[] = ['all', 'decide', 'pay', 'late', 'paid', 'rejected']

/** « /expenses#decide » ouvre directement les dépenses à valider (depuis l'accueil). */
function fromAddress(): Filter {
  const key = window.location.hash.slice(1)
  return Object.hasOwn(FILTERS, key) ? (key as Filter) : 'all'
}

function Chips({
  expenses,
  filter,
  onFilter,
}: {
  expenses: ExpenseItem[]
  filter: Filter
  onFilter: (filter: Filter) => void
}) {
  const counted = CHIPS.map((key) => ({
    key,
    count: expenses.filter(FILTERS[key].keeps).length,
  })).filter((chip) => chip.count > 0)
  if (counted.length < 3) return null
  return (
    <div className="chips" role="group" aria-label="Trier les dépenses" data-testid="expense-chips">
      {counted.map(({ key, count }) => (
        <button
          key={key}
          type="button"
          className="chip"
          aria-pressed={filter === key}
          onClick={() => onFilter(key)}
        >
          {FILTERS[key].label} <small>{count}</small>
        </button>
      ))}
    </div>
  )
}

// Trois repères au plus, et seulement s'ils disent quelque chose. Un clic montre ces dépenses.
const CARDS = [
  { key: 'late', icon: 'alert', tone: 'ko', label: 'En retard de paiement' },
  { key: 'decide', icon: 'clock', tone: 'attente', label: 'En attente de validation' },
  { key: 'pay', icon: 'expenses', tone: 'info', label: 'À payer' },
  { key: 'month', icon: 'check', tone: 'ok', label: 'Payées ce mois-ci' },
] as const

function Figures({
  expenses,
  filter,
  onFilter,
}: {
  expenses: ExpenseItem[]
  filter: Filter
  onFilter: (filter: Filter) => void
}) {
  const shown = CARDS.map((card) => ({
    ...card,
    items: expenses.filter(FILTERS[card.key].keeps),
  })).filter((card) => card.items.length > 0)
  if (shown.length === 0) return null
  return (
    <div className="key-figures" data-testid="expense-figures">
      {shown.map((card) => (
        <KeyFigure
          key={card.key}
          icon={card.icon}
          tone={card.tone}
          label={card.label}
          value={formatXaf(card.items.reduce((sum, e) => sum + Number(e.amount_xaf), 0))}
          note={card.items.length === 1 ? '1 dépense' : `${card.items.length} dépenses`}
          open={filter === card.key}
          onOpen={() => onFilter(filter === card.key ? 'all' : card.key)}
          testId={`expense-card-${card.key}`}
        />
      ))}
    </div>
  )
}

// Une dépense par ligne, l'essentiel seulement ; le reste s'ouvre dans le volet.
function ExpenseRows({
  expenses,
  onOpen,
  testId,
}: {
  expenses: ExpenseItem[]
  onOpen: (id: string) => void
  testId: string
}) {
  return (
    <ul className="records" data-testid={testId}>
      {expenses.map((e) => (
        <li key={e.id} data-testid="expense" data-status={e.status}>
          <button type="button" className="record" onClick={() => onOpen(e.id)}>
            <span className="record-main">
              <strong>{e.description}</strong>
              <span>{e.rationale}</span>
            </span>
            <span className="record-date">{formatLongDay(e.spent_on)}</span>
            <ExpenseStatus expense={e} />
            <span className="amount">{formatXaf(e.amount_xaf)}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

// Finance seule : le moyen de remboursement de l'auteur, affiché à la demande (consultation
// inscrite au journal d'audit).
function Reimbursement({ id }: { id: string }) {
  const [payout, setPayout] = useState<Payout | null>(null)
  const [missing, setMissing] = useState(false)
  async function show() {
    try {
      setPayout(await fetchExpensePayout(id))
    } catch {
      setMissing(true)
    }
  }
  if (missing)
    return (
      <p data-testid="expense-payout-missing">
        <small>Aucun moyen de remboursement saisi par l'employé.</small>
      </p>
    )
  if (!payout)
    return (
      <button
        type="button"
        className="button secondary"
        onClick={() => void show()}
        data-testid="expense-payout-show"
      >
        Voir le moyen de remboursement
      </button>
    )
  return (
    <p data-testid="expense-payout">
      {payout.kind === 'bank'
        ? `Virement · RIB ${payout.rib ?? ''}`
        : `${payout.operator === 'moov' ? 'Moov Money' : 'Airtel Money'} · ${payout.phone ?? ''}`}{' '}
      · {payout.holder}
    </p>
  )
}

function SubmitForm({
  view,
  onSubmit,
}: {
  view: ExpenseView
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const initial = () => ({
    department_id: view.departments[0]?.id ?? '',
    category_id: view.categories[0]?.id ?? '',
    amount: '',
    currency: 'XAF',
    spent_on: new Date().toISOString().slice(0, 10),
    description: '',
    rationale: '',
    paid_by: 'company',
    due_on: '',
  })
  const [form, setForm] = useState(initial)
  const [files, setFiles] = useState<File[]>([])
  const [sending, setSending] = useState(false)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSending(true)
    try {
      const ok = await onSubmit({
        ...form,
        amount: form.amount.replace(/\s/g, '').replace(',', '.'),
        due_on: form.due_on || null,
        file_ids: await Promise.all(files.map(async (f) => (await uploadFile(f)).id)),
      })
      if (ok) {
        setForm(initial())
        setFiles([])
      }
    } finally {
      setSending(false)
    }
  }

  return (
    <form className="form form-grid" onSubmit={submit} data-testid="expense-submit">
      <h2 className="wide">Nouvelle dépense</h2>
      <div className="wide">
        <FileDrop onFiles={setFiles} testId="expense-files" />
      </div>
      <label>
        Montant
        <input
          required
          inputMode="decimal"
          pattern="[0-9 ]+([.,][0-9]{1,2})?"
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
      <label className="wide">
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
      <label className="wide">
        Pourquoi
        <input
          required
          minLength={3}
          maxLength={500}
          value={form.rationale}
          onChange={(e) => set('rationale')(e.target.value)}
          name="rationale"
        />
      </label>
      <label>
        Catégorie
        <select value={form.category_id} onChange={(e) => set('category_id')(e.target.value)}>
          {view.categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      {view.departments.length > 1 && (
        <label>
          Pôle
          <select value={form.department_id} onChange={(e) => set('department_id')(e.target.value)}>
            {view.departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        Date
        <input
          type="date"
          required
          value={form.spent_on}
          onChange={(e) => set('spent_on')(e.target.value)}
        />
      </label>
      <label>
        Payée par
        <select value={form.paid_by} onChange={(e) => set('paid_by')(e.target.value)}>
          <option value="company">L'entreprise</option>
          <option value="employee">Moi (note de frais, à rembourser)</option>
        </select>
      </label>
      <label>
        À payer avant le (facultatif)
        <input
          type="date"
          min={form.spent_on}
          value={form.due_on}
          onChange={(e) => set('due_on')(e.target.value)}
          name="due_on"
        />
      </label>
      <div className="actions wide">
        <button type="submit" className="button" disabled={sending}>
          {sending ? 'Envoi…' : 'Enregistrer'}
        </button>
      </div>
    </form>
  )
}

function CategoryForm({ onSubmit }: { onSubmit: (name: string) => Promise<boolean> }) {
  const [name, setName] = useState('')
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault()
        void onSubmit(name).then((ok) => ok && setName(''))
      }}
      data-testid="category-create"
    >
      <label>
        Nouvelle catégorie
        <input
          required
          minLength={2}
          maxLength={80}
          value={name}
          onChange={(e) => setName(e.target.value)}
          name="category"
        />
      </label>
      <button type="submit" className="button">
        Ajouter
      </button>
    </form>
  )
}

const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric', timeZone: 'UTC' })

// Ce qui a été engagé chaque mois (dépenses approuvées ou payées), sur au moins deux mois.
function Trend({ expenses }: { expenses: ExpenseItem[] }) {
  const kept = expenses.filter((e) => e.status === 'approved' && e.payment_status !== 'cancelled')
  if (new Set(kept.map((e) => e.spent_on.slice(0, 7))).size < 2) return null
  return (
    <section className="panel" data-testid="expense-trend">
      <h2>Par mois</h2>
      <MonthLine
        label="Dépenses approuvées par mois"
        testId="expense-line"
        rows={kept.map((e) => ({
          period: e.spent_on,
          type: e.category,
          amount: Number(e.amount_xaf),
        }))}
      />
    </section>
  )
}

function Summary({ summary }: { summary: ExpenseSummary }) {
  return (
    <section data-testid="expense-summary">
      <p>Où part l'argent, mois par mois.</p>
      {summary.totals.length === 0 && <p>Aucune dépense approuvée pour le moment.</p>}
      {summary.totals.length > 0 && (
        <div className="panel">
          <MonthLine
            label="Dépenses par mois"
            testId="expense-months"
            rows={summary.totals.map((line) => ({
              period: line.period,
              type: line.category,
              amount: Number(line.total_xaf),
            }))}
          />
        </div>
      )}
      {summary.large.length > 0 && (
        <>
          <h2>Dépenses importantes</h2>
          <p>Au-dessus de {formatXaf(summary.threshold_xaf)}, chacune est expliquée.</p>
          <ul className="rows" data-testid="expense-large">
            {summary.large.map((e, index) => (
              <li key={`${e.spent_on}-${index}`} className="expense">
                <div className="expense-main">
                  <span className="row-title">{e.description}</span>
                  <small>
                    {e.category}, {e.department}, {formatDay(e.spent_on)}
                  </small>
                  <small>Pourquoi : {e.rationale}</small>
                </div>
                <div className="amount">{formatXaf(e.amount_xaf)}</div>
              </li>
            ))}
          </ul>
        </>
      )}
      {summary.totals.length > 0 && (
        <details className="disclosure">
          <summary>Voir chaque montant, par pôle et par type</summary>
          <div className="table-wrap">
            <table className="table" data-testid="expense-totals">
              <thead>
                <tr>
                  <th>Mois</th>
                  <th>Pôle</th>
                  <th>Catégorie</th>
                  <th className="number">Total</th>
                </tr>
              </thead>
              <tbody>
                {summary.totals.map((line) => (
                  <tr key={`${line.period}-${line.department}-${line.category}`}>
                    <td>{MONTH.format(new Date(`${line.period}T00:00:00Z`))}</td>
                    <td>{line.department}</td>
                    <td>{line.category}</td>
                    <td className="number">{formatXaf(line.total_xaf)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  )
}
