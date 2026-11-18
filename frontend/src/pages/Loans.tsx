import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  fetchLoans,
  NotSignedInError,
  recordLoan,
  proposeInterest,
  recordRepayment,
  reviewInterest,
  type LoanItem,
  type LoanView,
} from '../api'
import { INTEREST_LABELS } from '../labels'
import Help from '../components/Help'
import Meter from '../components/Meter'

// Prêts à l'entreprise (SPEC §6.B) : par un associé (compte courant) ou un tiers. La finance
// enregistre prêts et remboursements ; le capital restant dû se calcule à partir des
// remboursements de capital. Le taux convenu est affiché, jamais transformé en intérêts.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })

function xaf(value: string): string {
  return `${XAF.format(Number(value))} XAF`
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'repayment_refused') return 'Remboursement supérieur au capital restant dû.'
    if (error.code === 'repayment_date_refused')
      return 'Date impossible : ni avant le prêt, ni dans le futur.'
    if (error.code === 'loan_in_future') return 'Un prêt ne peut pas être daté du futur.'
    if (error.status === 403) return 'Seule la finance enregistre les prêts.'
    if (error.status === 422) return 'Vérifiez les champs : prêteur, montant ou pourquoi.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: LoanView }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Loans() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchLoans(controller.signal)
      .then((view) => setState({ type: 'ready', view }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      setState({ type: 'ready', view: await fetchLoans() })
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
        Prêts à l'entreprise <Help section="prets" />
      </h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Les prêts ne vous sont pas ouverts.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="loan-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.view.loans.length === 0 && <p>Aucun prêt enregistré.</p>}
          <ul className="list movements" data-testid="loans">
            {state.view.loans.map((loan) => (
              <Loan key={loan.id} loan={loan} canManage={state.view.can_manage} run={run} />
            ))}
          </ul>
          {state.view.can_manage && (
            <LoanForm view={state.view} onSubmit={(body) => run(() => recordLoan(body))} />
          )}
        </>
      )}
    </main>
  )
}

function Loan({
  loan,
  canManage,
  run,
}: {
  loan: LoanItem
  canManage: boolean
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [open, setOpen] = useState(false)
  const [kind, setKind] = useState<'principal' | 'interest'>('principal')
  const [amount, setAmount] = useState('')
  const [paidOn, setPaidOn] = useState('')
  const [rationale, setRationale] = useState('')

  return (
    <li data-testid="loan">
      <div>
        <strong>{xaf(loan.amount_xaf)}</strong> · {loan.lender}
        {loan.lender_kind === 'shareholder' ? ' (associé)' : ' (tiers)'}
        {loan.mine && ' · mon prêt'} · le {loan.granted_on}
        <br />
        <small data-testid="loan-outstanding">
          Restant dû : {xaf(loan.outstanding_xaf)} · intérêts versés : {xaf(loan.interest_paid_xaf)}
          {loan.monthly_interest_rate &&
            ` · taux convenu : ${loan.monthly_interest_rate} % par mois`}
          {loan.maturity_on && ` · échéance le ${loan.maturity_on}`}
        </small>
        {Number(loan.amount_xaf) > 0 && (
          <Meter
            value={
              ((Number(loan.amount_xaf) - Number(loan.outstanding_xaf)) / Number(loan.amount_xaf)) *
              100
            }
            label="Capital du prêt remboursé"
            testId="loan-repaid"
          />
        )}
        <br />
        <small>Pourquoi : {loan.rationale}</small>
        {loan.conditions && (
          <>
            <br />
            <small>Conditions : {loan.conditions}</small>
          </>
        )}
      </div>
      {loan.repayments.length > 0 && (
        <ul>
          {loan.repayments.map((r, index) => (
            <li key={`${r.paid_on}-${index}`}>
              <small>
                {r.paid_on} · {r.kind === 'principal' ? 'capital' : 'intérêts'} ·{' '}
                {xaf(r.amount_xaf)}
              </small>
            </li>
          ))}
        </ul>
      )}
      <Interest loan={loan} canManage={canManage} run={run} />
      {canManage && !open && (
        <button
          type="button"
          className="button secondary"
          onClick={() => setOpen(true)}
          data-testid="loan-repay"
        >
          Enregistrer un remboursement
        </button>
      )}
      {canManage && open && (
        <form
          className="form"
          onSubmit={(event: FormEvent) => {
            event.preventDefault()
            void run(() =>
              recordRepayment(loan.id, {
                kind,
                amount: amount.replace(/\s/g, '').replace(',', '.'),
                paid_on: paidOn,
                rationale,
              }),
            ).then((ok) => ok && setOpen(false))
          }}
        >
          <label>
            Nature
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value as 'principal' | 'interest')}
              name="kind"
            >
              <option value="principal">Capital</option>
              <option value="interest">Intérêts</option>
            </select>
          </label>
          <label>
            Montant (XAF)
            <input
              required
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              name="amount"
            />
          </label>
          <label>
            Payé le
            <input
              required
              type="date"
              value={paidOn}
              onChange={(e) => setPaidOn(e.target.value)}
              name="paid_on"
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
          <button type="submit" className="button" data-testid="loan-repay-confirm">
            Enregistrer
          </button>
        </form>
      )}
    </li>
  )
}

// Méthode d'intérêts paramétrable (porteur, 18/11/2026) : la finance la choisit ; le Président
// la valide si le réglage l'exige. Le montant affiché est un calcul indicatif.
function Interest({
  loan,
  canManage,
  run,
}: {
  loan: LoanItem
  canManage: boolean
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [open, setOpen] = useState(false)
  const [method, setMethod] = useState<'none' | 'simple' | 'compound'>('simple')
  const [dayCount, setDayCount] = useState('30_360')
  const [rationale, setRationale] = useState('')
  const [refusing, setRefusing] = useState(false)
  const [reason, setReason] = useState('')
  const pending = loan.pending_terms
  return (
    <div className="interest" data-testid="loan-interest">
      <small>
        Intérêts : {INTEREST_LABELS[loan.interest_method]}
        {loan.day_count && ` (${INTEREST_LABELS[loan.day_count]})`}
        {loan.interest_due_xaf !== null && (
          <>
            {' '}
            · courus non versés (indicatif) :{' '}
            <strong data-testid="loan-interest-due">{xaf(loan.interest_due_xaf)}</strong>
          </>
        )}
      </small>
      {pending && (
        <div className="notice attente" data-testid="loan-interest-pending">
          <p>
            Proposé : {INTEREST_LABELS[pending.method]} ({INTEREST_LABELS[pending.day_count]}) ·{' '}
            {pending.rationale} · attend le Président.
          </p>
          {loan.can_review && !refusing && (
            <div className="actions">
              <button
                type="button"
                className="button"
                data-testid="loan-interest-approve"
                onClick={() => void run(() => reviewInterest(pending.id, 'approved'))}
              >
                Valider
              </button>
              <button type="button" className="button secondary" onClick={() => setRefusing(true)}>
                Refuser
              </button>
            </div>
          )}
          {refusing && (
            <form
              className="actions"
              onSubmit={(event) => {
                event.preventDefault()
                void run(() => reviewInterest(pending.id, 'rejected', reason))
              }}
            >
              <input
                name="reason"
                placeholder="Motif"
                required
                minLength={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
              <button type="submit" className="button">
                Confirmer
              </button>
            </form>
          )}
        </div>
      )}
      {canManage && !pending && !open && (
        <button
          type="button"
          className="button secondary"
          data-testid="loan-interest-change"
          onClick={() => setOpen(true)}
        >
          Choisir la méthode d'intérêts
        </button>
      )}
      {canManage && open && (
        <form
          className="form"
          onSubmit={(event: FormEvent) => {
            event.preventDefault()
            void run(() =>
              proposeInterest(loan.id, { method, day_count: dayCount, rationale }),
            ).then((ok) => ok && setOpen(false))
          }}
        >
          <label>
            Méthode
            <select
              name="method"
              value={method}
              onChange={(e) => setMethod(e.target.value as 'none' | 'simple' | 'compound')}
            >
              <option value="none">{INTEREST_LABELS.none}</option>
              <option value="simple">{INTEREST_LABELS.simple}</option>
              <option value="compound">{INTEREST_LABELS.compound}</option>
            </select>
          </label>
          <label>
            Base de jours
            <select name="day_count" value={dayCount} onChange={(e) => setDayCount(e.target.value)}>
              <option value="30_360">Mois de 30 jours</option>
              <option value="actual_365">Jours réels sur 365</option>
            </select>
          </label>
          <label>
            Pourquoi
            <input
              name="rationale"
              required
              minLength={3}
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
            />
          </label>
          <button type="submit" className="button" data-testid="loan-interest-submit">
            Proposer
          </button>
        </form>
      )}
    </div>
  )
}

function LoanForm({
  view,
  onSubmit,
}: {
  view: LoanView
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const initial = () => ({
    lender_kind: 'third_party',
    shareholder_id: view.shareholders[0]?.shareholder_id ?? '',
    lender_name: '',
    amount: '',
    granted_on: '',
    maturity_on: '',
    monthly_interest_rate: '',
    conditions: '',
    rationale: '',
  })
  const [form, setForm] = useState(initial)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const shareholder = form.lender_kind === 'shareholder'
    const ok = await onSubmit({
      lender_kind: form.lender_kind,
      shareholder_id: shareholder ? form.shareholder_id : null,
      lender_name: shareholder ? null : form.lender_name,
      amount: form.amount.replace(/\s/g, '').replace(',', '.'),
      granted_on: form.granted_on,
      maturity_on: form.maturity_on || null,
      monthly_interest_rate: form.monthly_interest_rate.replace(',', '.') || null,
      conditions: form.conditions || null,
      rationale: form.rationale,
    })
    if (ok) setForm(initial())
  }

  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="loan-form">
      <h2>Enregistrer un prêt</h2>
      <label>
        Prêteur
        <select
          value={form.lender_kind}
          onChange={(e) => set('lender_kind')(e.target.value)}
          name="lender_kind"
        >
          <option value="third_party">Un tiers</option>
          <option value="shareholder">Un associé (compte courant)</option>
        </select>
      </label>
      {form.lender_kind === 'shareholder' ? (
        <label>
          Associé
          <select
            required
            value={form.shareholder_id}
            onChange={(e) => set('shareholder_id')(e.target.value)}
            name="shareholder_id"
          >
            {view.shareholders.map((s) => (
              <option key={s.shareholder_id} value={s.shareholder_id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <label>
          Nom du prêteur
          <input
            required
            minLength={3}
            maxLength={140}
            value={form.lender_name}
            onChange={(e) => set('lender_name')(e.target.value)}
            name="lender_name"
          />
        </label>
      )}
      <label>
        Montant (XAF)
        <input
          required
          inputMode="decimal"
          value={form.amount}
          onChange={(e) => set('amount')(e.target.value)}
          name="amount"
        />
      </label>
      <label>
        Date du prêt
        <input
          required
          type="date"
          value={form.granted_on}
          onChange={(e) => set('granted_on')(e.target.value)}
          name="granted_on"
        />
      </label>
      <label>
        Échéance (facultatif)
        <input
          type="date"
          min={form.granted_on}
          value={form.maturity_on}
          onChange={(e) => set('maturity_on')(e.target.value)}
          name="maturity_on"
        />
      </label>
      <label>
        Taux d'intérêt mensuel convenu, en % (facultatif)
        <input
          inputMode="decimal"
          value={form.monthly_interest_rate}
          onChange={(e) => set('monthly_interest_rate')(e.target.value)}
          name="monthly_interest_rate"
        />
      </label>
      <label>
        Conditions (facultatif)
        <input
          maxLength={1000}
          value={form.conditions}
          onChange={(e) => set('conditions')(e.target.value)}
          name="conditions"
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
      <button type="submit" className="button" data-testid="loan-submit">
        Enregistrer le prêt
      </button>
    </form>
  )
}
