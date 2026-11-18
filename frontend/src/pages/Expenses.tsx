import { useEffect, useState, type FormEvent } from 'react'

import {
  addExpenseFiles,
  ApiError,
  createExpenseCategory,
  cancelExpense,
  decideExpense,
  fetchExpensePayout,
  payExpense,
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
import Help from '../components/Help'

// Dépenses (SPEC §6.C, circuit §5.3). Saisie plus rapide qu'un message : pôle et date
// pré-remplis, photo du justificatif prise directement sur le téléphone. Valider ou refuser
// (motif obligatoire) n'apparaît que pour le valideur attendu ; le serveur reste seul juge.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })

const STATUS: Record<ExpenseItem['status'], string> = {
  submitted: 'En attente de validation',
  partially_approved: 'Première validation faite, seconde attendue',
  approved: 'Approuvée',
  rejected: 'Refusée',
  blocked: 'Bloquée : personne ne peut la valider (alerte envoyée)',
}

const PAYMENT: Record<NonNullable<ExpenseItem['payment_status']>, string> = {
  to_pay: 'À payer',
  overdue: 'En retard : échéance passée sans paiement',
  paid: 'Payée',
  cancelled: 'Paiement annulé',
  blocked: 'Paiement bloqué : personne ne peut la payer (alerte envoyée)',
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
      <p>
        <a href="/account">← Mon compte</a>
      </p>
      <h1>
        Dépenses <Help section="depenses" />
      </h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Les dépenses ne vous sont pas ouvertes.</p>}
      {state.type === 'summary' && <Summary summary={state.summary} />}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="expense-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.view.departments.length > 0 && state.view.categories.length > 0 && (
            <SubmitForm view={state.view} onSubmit={(body) => run(() => submitExpense(body))} />
          )}
          {state.view.departments.length > 0 && state.view.categories.length === 0 && (
            <p>Aucune catégorie de dépense : la finance doit en créer une d'abord.</p>
          )}
          <h2>Dépenses</h2>
          {state.view.expenses.length === 0 && <p>Aucune dépense pour l'instant.</p>}
          <ul className="list movements" data-testid="expenses">
            {state.view.expenses.map((e) => (
              <Expense
                key={e.id}
                expense={e}
                onApprove={() => run(() => decideExpense(e.id, 'approve'))}
                onReject={(reason) => run(() => decideExpense(e.id, 'reject', reason))}
                onPay={(paidOn, reference) => run(() => payExpense(e.id, paidOn, reference))}
                onCancel={(reason) => run(() => cancelExpense(e.id, reason))}
                onAddFiles={(files) =>
                  run(async () =>
                    addExpenseFiles(
                      e.id,
                      await Promise.all(files.map(async (f) => (await uploadFile(f)).id)),
                    ),
                  )
                }
              />
            ))}
          </ul>
          {state.view.can_manage_categories && (
            <CategoryForm onSubmit={(name) => run(() => createExpenseCategory(name))} />
          )}
        </>
      )}
    </main>
  )
}

function Expense({
  expense: e,
  onApprove,
  onReject,
  onPay,
  onCancel,
  onAddFiles,
}: {
  expense: ExpenseItem
  onApprove: () => Promise<boolean>
  onReject: (reason: string) => Promise<boolean>
  onPay: (paidOn: string, reference: string) => Promise<boolean>
  onCancel: (reason: string) => Promise<boolean>
  onAddFiles: (files: File[]) => Promise<boolean>
}) {
  const [refusing, setRefusing] = useState(false)
  const [reason, setReason] = useState('')
  const amount =
    e.currency === 'XAF'
      ? `${XAF.format(Number(e.amount_xaf))} XAF`
      : `${e.amount_original} ${e.currency} (${XAF.format(Number(e.amount_xaf))} XAF)`
  return (
    <li data-testid="expense" data-status={e.status}>
      <div>
        <strong>{amount}</strong> · {e.category} · {e.department} · {e.spent_on}
        {e.due_on && <span data-testid="expense-due"> · échéance le {e.due_on}</span>}
        <br />
        {e.description}
        <br />
        <small>
          Pourquoi : {e.rationale} · {e.mine ? 'ma dépense' : e.author}
          {e.paid_by === 'employee' && ' · avancée (note de frais)'}
          {e.files > 0 ? ` · ${e.files} justificatif(s)` : ' · justificatif manquant'}
        </small>
        <br />
        <small data-testid="expense-status">
          {STATUS[e.status]}
          {e.rejection_reason && ` · motif : ${e.rejection_reason}`}
        </small>
        {e.payment_status && (
          <>
            <br />
            <small data-testid="expense-payment" data-payment={e.payment_status}>
              {PAYMENT[e.payment_status]}
              {e.paid_on && ` le ${e.paid_on}`}
              {e.cancel_reason && ` · motif : ${e.cancel_reason}`}
            </small>
          </>
        )}
      </div>
      {e.mine && e.files === 0 && e.status !== 'rejected' && (
        <label className="button secondary">
          Ajouter le justificatif
          <input
            type="file"
            hidden
            multiple
            accept="image/*,.pdf,.heic,.docx,.xlsx"
            capture="environment"
            onChange={(event) => {
              const files = Array.from(event.target.files ?? [])
              if (files.length > 0) void onAddFiles(files)
            }}
            data-testid="expense-add-files"
          />
        </label>
      )}
      {e.can_decide && !refusing && (
        <div className="actions">
          <button
            type="button"
            className="button"
            onClick={() => void onApprove()}
            data-testid="expense-approve"
          >
            Valider
          </button>
          <button
            type="button"
            className="button secondary"
            onClick={() => setRefusing(true)}
            data-testid="expense-reject"
          >
            Refuser
          </button>
        </div>
      )}
      {e.can_decide && refusing && (
        <form
          className="form"
          onSubmit={(event) => {
            event.preventDefault()
            void onReject(reason).then((ok) => ok && setRefusing(false))
          }}
        >
          <label>
            Motif du refus
            <input
              required
              minLength={3}
              maxLength={500}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              name="reason"
            />
          </label>
          <button type="submit" className="button" data-testid="expense-reject-confirm">
            Confirmer le refus
          </button>
        </form>
      )}
      {e.can_settle && e.paid_by === 'employee' && <Reimbursement id={e.id} />}
      {e.can_settle && <Settle onPay={onPay} onCancel={onCancel} />}
    </li>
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

function Settle({
  onPay,
  onCancel,
}: {
  onPay: (paidOn: string, reference: string) => Promise<boolean>
  onCancel: (reason: string) => Promise<boolean>
}) {
  const [mode, setMode] = useState<'idle' | 'pay' | 'cancel'>('idle')
  const [paidOn, setPaidOn] = useState(today())
  const [reference, setReference] = useState('')
  const [reason, setReason] = useState('')
  if (mode === 'idle')
    return (
      <div className="actions">
        <button
          type="button"
          className="button"
          onClick={() => setMode('pay')}
          data-testid="expense-pay"
        >
          Marquer payée
        </button>
        <button
          type="button"
          className="button secondary"
          onClick={() => setMode('cancel')}
          data-testid="expense-cancel"
        >
          Annuler le paiement
        </button>
      </div>
    )
  if (mode === 'pay')
    return (
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          void onPay(paidOn, reference.trim()).then((ok) => ok && setMode('idle'))
        }}
      >
        <label>
          Payée le
          <input
            type="date"
            required
            max={today()}
            value={paidOn}
            onChange={(event) => setPaidOn(event.target.value)}
            name="paid_on"
          />
        </label>
        <label>
          Référence du virement ou du reçu (facultatif, jamais un RIB)
          <input
            maxLength={100}
            value={reference}
            onChange={(event) => setReference(event.target.value)}
            name="reference"
          />
        </label>
        <button type="submit" className="button" data-testid="expense-pay-confirm">
          Confirmer le paiement
        </button>
      </form>
    )
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault()
        void onCancel(reason).then((ok) => ok && setMode('idle'))
      }}
    >
      <label>
        Pourquoi annuler
        <input
          required
          minLength={3}
          maxLength={500}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          name="cancel_reason"
        />
      </label>
      <button type="submit" className="button" data-testid="expense-cancel-confirm">
        Confirmer l'annulation
      </button>
    </form>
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
    <form className="form" onSubmit={submit} data-testid="expense-submit">
      <h2>Nouvelle dépense</h2>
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
      <label>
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
        Échéance de paiement (dépense à venir, facultatif)
        <input
          type="date"
          min={form.spent_on}
          value={form.due_on}
          onChange={(e) => set('due_on')(e.target.value)}
          name="due_on"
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
        Justificatif (photo ou fichier)
        <input
          type="file"
          multiple
          accept="image/*,.pdf,.heic,.docx,.xlsx"
          capture="environment"
          onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
          data-testid="expense-files"
        />
      </label>
      <button type="submit" className="button" disabled={sending}>
        {sending ? 'Envoi…' : 'Envoyer'}
      </button>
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
      <h2>Catégories</h2>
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

function Summary({ summary }: { summary: ExpenseSummary }) {
  return (
    <section data-testid="expense-summary">
      <p>
        Dépenses approuvées : totaux par mois, pôle et catégorie. Les dépenses de plus de{' '}
        {XAF.format(Number(summary.threshold_xaf))} XAF sont détaillées.
      </p>
      {summary.totals.length === 0 && <p>Aucune dépense approuvée pour le moment.</p>}
      {summary.totals.length > 0 && (
        <div className="table-wrap">
          <table className="table" data-testid="expense-totals">
            <thead>
              <tr>
                <th>Mois</th>
                <th>Pôle</th>
                <th>Catégorie</th>
                <th>Total</th>
              </tr>
            </thead>
            <tbody>
              {summary.totals.map((line) => (
                <tr key={`${line.period}-${line.department}-${line.category}`}>
                  <td>{MONTH.format(new Date(`${line.period}T00:00:00Z`))}</td>
                  <td>{line.department}</td>
                  <td>{line.category}</td>
                  <td>{XAF.format(Number(line.total_xaf))} XAF</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {summary.large.length > 0 && (
        <>
          <h2>Dépenses importantes</h2>
          <ul className="list movements" data-testid="expense-large">
            {summary.large.map((e, index) => (
              <li key={`${e.spent_on}-${index}`}>
                <div>
                  <strong>{XAF.format(Number(e.amount_xaf))} XAF</strong> · {e.category} ·{' '}
                  {e.department} · {e.spent_on}
                  <br />
                  {e.description}
                  <br />
                  <small>Pourquoi : {e.rationale}</small>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
