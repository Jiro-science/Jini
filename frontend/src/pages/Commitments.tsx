import { useEffect, useState, type FormEvent } from 'react'

import {
  addCommitmentAmount,
  answerRenewal,
  ApiError,
  changeCommitmentStatus,
  createCommitment,
  fetchCommitments,
  NotSignedInError,
  type CommitmentItem,
  type CommitmentView,
} from '../api'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import { formatDay, formatLongDay, formatXaf } from '../format'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'

// Engagements récurrents (SPEC §6.D) : loyer, assurances, abonnements… Chaque échéance crée une
// dépense à payer qui suit le circuit de validation. La finance et le Président les gèrent ; le
// référent répond à « Toujours utile ? » avant la date limite de résiliation. Rien ne s'efface :
// un nouveau montant s'ajoute avec sa date d'effet ; un arrêt est définitif.

const KIND: Record<string, string> = {
  rent: 'Loyer',
  insurance: 'Assurance',
  telecom: 'Téléphonie',
  software: 'Logiciel',
  hosting: 'Hébergement',
  domain: 'Nom de domaine',
  service_contract: 'Contrat de service',
  equipment_rental: 'Location de matériel',
  membership: 'Adhésion',
  other: 'Autre',
}

const PERIOD: Record<CommitmentItem['periodicity'], string> = {
  monthly: 'Chaque mois',
  quarterly: 'Chaque trimestre',
  yearly: 'Chaque année',
}

const TONE: Record<CommitmentItem['status'], string> = {
  active: 'ok',
  suspended: 'attente',
  stopped: '',
}

const STATUS: Record<CommitmentItem['status'], string> = {
  active: 'Actif',
  suspended: 'Suspendu',
  stopped: 'Arrêté',
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'commitment_transition_refused')
      return 'Changement impossible depuis ce statut (un arrêt est définitif).'
    if (error.code === 'commitment_stopped') return 'Engagement arrêté.'
    if (error.code === 'renewal_not_due') return 'Aucune question de renouvellement en cours.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
    if (error.status === 422)
      return 'Vérifiez les champs : un montant, une date ou un pourquoi est refusé.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: CommitmentView }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Commitments() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchCommitments(controller.signal)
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
      setState({ type: 'ready', view: await fetchCommitments() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Engagements récurrents"
        help={<Help section="engagements" />}
        lead="Ce qui revient : loyers, abonnements, contrats."
        action={
          state.type === 'ready' &&
          state.view.can_manage && (
            <NewItem label="Nouvel engagement" testId="commitment-new" failure={failure}>
              {(closing) => (
                <CreateForm
                  view={state.view}
                  onSubmit={closing((body: Record<string, unknown>) =>
                    run(() => createCommitment(body)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Les engagements ne vous sont pas ouverts.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="commitment-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.view.commitments.length === 0 && <p>Aucun engagement pour l'instant.</p>}
          {state.view.commitments.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="commitments">
                {state.view.commitments.map((c) => (
                  <RecordRow
                    key={c.id}
                    testId="commitment"
                    title={c.name}
                    note={c.rationale}
                    date={c.next_due_on && formatLongDay(c.next_due_on)}
                    status={
                      c.can_answer
                        ? { label: 'Toujours utile ?', tone: 'attente' }
                        : c.outdated_expenses.some((e) => !e.correcting)
                          ? { label: 'Dépense à revoir', tone: 'attente' }
                          : { label: STATUS[c.status], tone: TONE[c.status] }
                    }
                    amount={amountOf(c)}
                    onOpen={() => setOpenId(c.id)}
                  />
                ))}
              </ul>
            </div>
          )}
          {state.view.commitments
            .filter((c) => c.id === openId)
            .map((c) => (
              <Commitment
                key={c.id}
                item={c}
                canManage={state.view.can_manage}
                run={run}
                failure={failure}
                onClose={() => setOpenId(null)}
              />
            ))}
        </>
      )}
    </main>
  )
}

/** Montant en cours ou, avant la première échéance, celui qui est prévu. */
function amountOf(c: CommitmentItem): string | undefined {
  const amount = c.current_amount_xaf ?? c.next_amount_xaf
  return amount ? formatXaf(amount) : undefined
}

function Commitment({
  item: c,
  canManage,
  run,
  failure,
  onClose,
}: {
  item: CommitmentItem
  canManage: boolean
  run: (action: () => Promise<unknown>) => Promise<boolean>
  failure: string | null
  onClose: () => void
}) {
  const [mode, setMode] = useState<'idle' | 'amount' | 'suspend' | 'resume' | 'stop' | 'no'>('idle')
  const [reason, setReason] = useState('')
  const [amount, setAmount] = useState('')
  const [validFrom, setValidFrom] = useState('')

  // Même date de début : la nouvelle saisie remplace ce montant, qui reste dans l'historique.
  const replaced = c.amounts.find((a) => a.valid_from === validFrom && !a.replaced)

  function done(ok: boolean) {
    if (ok) {
      setMode('idle')
      setReason('')
      setAmount('')
      setValidFrom('')
    }
  }

  return (
    <RecordSheet
      testId="commitment-sheet"
      title={c.name}
      amount={amountOf(c) ?? 'Montant à venir'}
      status={{ label: STATUS[c.status], tone: TONE[c.status] }}
      failure={failure}
      onClose={onClose}
      facts={[
        ['Pourquoi', c.rationale],
        ['Rythme', PERIOD[c.periodicity]],
        [
          'Prochaine échéance',
          c.next_due_on &&
            formatLongDay(c.next_due_on) +
              (c.next_amount_xaf &&
              c.current_amount_xaf &&
              c.next_amount_xaf !== c.current_amount_xaf
                ? `, ${formatXaf(c.next_amount_xaf)}`
                : ''),
        ],
        ['Résilier avant', c.termination_deadline && formatLongDay(c.termination_deadline)],
        ['Type', KIND[c.kind] ?? c.kind],
        ['Pôle', c.department],
        ['Catégorie', c.category],
        ['Référent', c.mine ? 'Vous' : c.referent],
      ]}
      actions={
        ((canManage && c.status !== 'stopped') || mode !== 'idle') && (
          <>
            {canManage && c.status !== 'stopped' && mode === 'idle' && (
              <div className="actions">
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setMode('amount')}
                  data-testid="commitment-amount"
                >
                  Nouveau montant
                </button>
                {c.status === 'active' && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setMode('suspend')}
                    data-testid="commitment-suspend"
                  >
                    Suspendre
                  </button>
                )}
                {c.status === 'suspended' && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setMode('resume')}
                    data-testid="commitment-resume"
                  >
                    Reprendre
                  </button>
                )}
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setMode('stop')}
                  data-testid="commitment-stop"
                >
                  Arrêter
                </button>
              </div>
            )}
            {mode === 'amount' && (
              <form
                className="form"
                onSubmit={(event) => {
                  event.preventDefault()
                  void run(() =>
                    addCommitmentAmount(c.id, {
                      amount: amount.replace(/\s/g, '').replace(',', '.'),
                      valid_from: validFrom,
                      rationale: reason,
                    }),
                  ).then(done)
                }}
              >
                <label>
                  Montant (XAF)
                  <input
                    required
                    inputMode="decimal"
                    pattern="[0-9 ]+([.,][0-9]{1,2})?"
                    title="Un nombre, par exemple 25 000"
                    value={amount}
                    onChange={(e) => setAmount(e.target.value)}
                    name="amount"
                  />
                </label>
                <label>
                  À partir du
                  <input
                    required
                    type="date"
                    value={validFrom}
                    onChange={(e) => setValidFrom(e.target.value)}
                    name="valid_from"
                  />
                </label>
                {replaced && (
                  <p className="discreet" role="status" data-testid="commitment-replaces">
                    Ce montant remplace {formatXaf(replaced.amount_xaf)} à partir du{' '}
                    {formatLongDay(replaced.valid_from)}.
                  </p>
                )}
                <Reason value={reason} onChange={setReason} />
                <button type="submit" className="button" data-testid="commitment-amount-confirm">
                  Enregistrer le montant
                </button>
              </form>
            )}
            {(mode === 'suspend' || mode === 'resume' || mode === 'stop' || mode === 'no') && (
              <form
                className="form"
                onSubmit={(event) => {
                  event.preventDefault()
                  const action =
                    mode === 'no'
                      ? () => answerRenewal(c.id, 'no', reason)
                      : () => changeCommitmentStatus(c.id, mode, reason)
                  void run(action).then(done)
                }}
              >
                <Reason value={reason} onChange={setReason} />
                <button type="submit" className="button" data-testid="commitment-confirm">
                  {mode === 'stop' || mode === 'no'
                    ? "Confirmer l'arrêt (définitif)"
                    : mode === 'suspend'
                      ? 'Confirmer la suspension'
                      : 'Confirmer la reprise'}
                </button>
              </form>
            )}
          </>
        )
      }
    >
      {c.can_answer && mode !== 'no' && (
        <div className="notice" data-testid="commitment-renewal">
          <p>
            Toujours utile ?{' '}
            {c.renewal_deadline && `Réponse attendue avant le ${formatDay(c.renewal_deadline)}.`}
          </p>
          <div className="actions">
            <button
              type="button"
              className="button"
              onClick={() => void run(() => answerRenewal(c.id, 'yes'))}
              data-testid="commitment-renewal-yes"
            >
              Oui, à renouveler
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={() => setMode('no')}
              data-testid="commitment-renewal-no"
            >
              Non, à arrêter
            </button>
          </div>
        </div>
      )}
      {c.outdated_expenses.length > 0 && (
        <div className="notice" data-testid="commitment-outdated">
          <p>Dépenses créées avec l'ancien montant. Jini ne les modifie pas.</p>
          <ul className="history">
            {c.outdated_expenses.map((e) => (
              <li key={e.due_on}>
                <strong>
                  {formatLongDay(e.due_on)} : {formatXaf(e.amount_xaf)} au lieu de{' '}
                  {formatXaf(e.expected_xaf)}
                </strong>
                <small>
                  {e.correcting
                    ? 'Payée. La correction attend le Président.'
                    : e.paid
                      ? 'Payée : « Corriger le montant » dans « Dépenses ».'
                      : 'À refuser ou à annuler dans « Dépenses », puis à saisir au bon montant.'}
                </small>
              </li>
            ))}
          </ul>
        </div>
      )}
      {c.amounts.length > 1 && (
        <details data-testid="commitment-history">
          <summary>Historique des montants</summary>
          <ul className="history">
            {c.amounts.toReversed().map((a) => (
              <li key={a.recorded_at}>
                <strong>
                  {formatXaf(a.amount_xaf)} à partir du {formatLongDay(a.valid_from)}
                  {a.replaced && ' (remplacé)'}
                </strong>
                <small>{a.rationale}</small>
              </li>
            ))}
          </ul>
        </details>
      )}
    </RecordSheet>
  )
}

function Reason({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <label>
      Pourquoi
      <input
        required
        minLength={3}
        maxLength={500}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        name="reason"
      />
    </label>
  )
}

function CreateForm({
  view,
  onSubmit,
}: {
  view: CommitmentView
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const initial = () => ({
    name: '',
    kind: 'rent',
    referent_id: view.people[0]?.id ?? '',
    department_id: view.departments[0]?.id ?? '',
    category_id: view.categories[0]?.id ?? '',
    rationale: '',
    periodicity: 'monthly',
    first_due_on: '',
    termination_deadline: '',
    reminder_days: '30',
    amount: '',
  })
  const [form, setForm] = useState(initial)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const ok = await onSubmit({
      ...form,
      amount: form.amount.replace(/\s/g, '').replace(',', '.'),
      reminder_days: Number(form.reminder_days),
      termination_deadline: form.termination_deadline || null,
    })
    if (ok) setForm(initial())
  }

  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="commitment-create">
      <h2>Nouvel engagement</h2>
      <label>
        Nom
        <input
          required
          minLength={3}
          maxLength={120}
          value={form.name}
          onChange={(e) => set('name')(e.target.value)}
          name="name"
        />
      </label>
      <label>
        Type
        <select value={form.kind} onChange={(e) => set('kind')(e.target.value)} name="kind">
          {Object.entries(KIND).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Référent
        <select
          required
          value={form.referent_id}
          onChange={(e) => set('referent_id')(e.target.value)}
          name="referent_id"
        >
          {view.people.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Pôle
        <select
          required
          value={form.department_id}
          onChange={(e) => set('department_id')(e.target.value)}
          name="department_id"
        >
          {view.departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Catégorie de dépense
        <select
          required
          value={form.category_id}
          onChange={(e) => set('category_id')(e.target.value)}
          name="category_id"
        >
          {view.categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Périodicité
        <select
          value={form.periodicity}
          onChange={(e) => set('periodicity')(e.target.value)}
          name="periodicity"
        >
          <option value="monthly">Mensuelle</option>
          <option value="quarterly">Trimestrielle</option>
          <option value="yearly">Annuelle</option>
        </select>
      </label>
      <label>
        Montant (XAF)
        <input
          required
          inputMode="decimal"
          pattern="[0-9 ]+([.,][0-9]{1,2})?"
          title="Un nombre, par exemple 25 000"
          value={form.amount}
          onChange={(e) => set('amount')(e.target.value)}
          name="amount"
        />
      </label>
      <label>
        Première échéance
        <input
          required
          type="date"
          value={form.first_due_on}
          onChange={(e) => set('first_due_on')(e.target.value)}
          name="first_due_on"
        />
      </label>
      <label>
        Date limite de résiliation (facultatif)
        <input
          type="date"
          min={form.first_due_on}
          value={form.termination_deadline}
          onChange={(e) => set('termination_deadline')(e.target.value)}
          name="termination_deadline"
        />
      </label>
      <label>
        Rappel « Toujours utile ? », jours avant
        <input
          type="number"
          min={1}
          max={365}
          value={form.reminder_days}
          onChange={(e) => set('reminder_days')(e.target.value)}
          name="reminder_days"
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
      <button type="submit" className="button" data-testid="commitment-create-submit">
        Créer l'engagement
      </button>
    </form>
  )
}
