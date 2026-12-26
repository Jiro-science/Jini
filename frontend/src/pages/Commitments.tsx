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
import {
  AmountField,
  Choice,
  DateField,
  FormFoot,
  Optional,
  ShortChoice,
  Why,
} from '../components/Fields'
import FilteredList from '../components/FilteredList'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import { formatDay, formatXaf } from '../format'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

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
      return 'Vérifiez les champs : un montant, une date ou un pourquoi est refusé.'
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
    show(
      () => fetchCommitments(controller.signal),
      (view) => setState({ type: 'ready', view }),
    ).catch((error: unknown) => {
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
        lead="Ce qui revient : loyers, abonnements, contrats."
        action={
          state.type === 'ready' &&
          state.view.can_manage && (
            <NewItem
              label="Nouvel engagement"
              testId="commitment-new"
              done="L'engagement est bien enregistré."
              failure={failure}
            >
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
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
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
              <FilteredList
                rows={state.view.commitments}
                text={(c) => `${c.name} ${c.rationale} ${KIND[c.kind] ?? ''} ${c.department}`}
                placeholder="Chercher un engagement"
                all="Tous"
                kinds={[
                  { key: 'active', label: 'Actifs', keeps: (c) => c.status === 'active' },
                  { key: 'suspended', label: 'Suspendus', keeps: (c) => c.status === 'suspended' },
                  { key: 'stopped', label: 'Arrêtés', keeps: (c) => c.status === 'stopped' },
                ]}
                label="Filtrer par état"
                testId="commitment-filters"
                listTestId="commitments"
              >
                {(c) => (
                  <RecordRow
                    key={c.id}
                    testId="commitment"
                    title={c.name}
                    note={c.rationale}
                    dateLabel="Prochaine échéance"
                    date={c.next_due_on && formatDay(c.next_due_on)}
                    status={
                      c.can_answer
                        ? { label: 'Toujours utile ?', tone: 'attente' }
                        : c.outdated_expenses.some((e) => !e.correcting)
                          ? { label: 'Dépense à revoir', tone: 'attente' }
                          : { label: STATUS[c.status], tone: TONE[c.status] }
                    }
                    amount={amountOf(c) ?? <span className="tag attente">Montant à venir</span>}
                    onOpen={() => setOpenId(c.id)}
                  />
                )}
              </FilteredList>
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
            formatDay(c.next_due_on) +
              (c.next_amount_xaf &&
              c.current_amount_xaf &&
              c.next_amount_xaf !== c.current_amount_xaf
                ? `, ${formatXaf(c.next_amount_xaf)}`
                : ''),
        ],
        ['Résilier avant', c.termination_deadline && formatDay(c.termination_deadline)],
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
                <AmountField
                  label="Nouveau montant"
                  name="amount"
                  value={amount}
                  onChange={setAmount}
                />
                <DateField
                  label="À partir du"
                  name="valid_from"
                  required
                  value={validFrom}
                  onChange={setValidFrom}
                />
                {replaced && (
                  <p className="discreet" role="status" data-testid="commitment-replaces">
                    Ce montant remplace {formatXaf(replaced.amount_xaf)} à partir du{' '}
                    {formatDay(replaced.valid_from)}.
                  </p>
                )}
                <Why name="reason" value={reason} onChange={setReason} />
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
                <Why name="reason" value={reason} onChange={setReason} />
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
            Toujours utile ?{' '}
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
                  {formatDay(e.due_on)} : {formatXaf(e.amount_xaf)} au lieu de{' '}
                  {formatXaf(e.expected_xaf)}
                </strong>
                <small>
                  {e.correcting
                    ? 'Payée. La correction attend le Président.'
                    : e.paid
                      ? 'Payée : « Corriger le montant » dans « Dépenses ».'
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
                  {formatXaf(a.amount_xaf)} à partir du {formatDay(a.valid_from)}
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
      <AmountField
        label="Montant à chaque échéance"
        name="amount"
        value={form.amount}
        onChange={set('amount')}
      />
      <label>
        Nom
        <input
          required
          minLength={3}
          maxLength={120}
          placeholder="Ex. : loyer du bureau d'Akanda"
          value={form.name}
          onChange={(e) => set('name')(e.target.value)}
          name="name"
        />
      </label>
      <Choice
        legend="Rythme"
        name="periodicity"
        value={form.periodicity}
        onChange={set('periodicity')}
        options={Object.entries(PERIOD).map(([value, label]) => ({ value, label }))}
      />
      <DateField
        label="Première échéance"
        name="first_due_on"
        required
        value={form.first_due_on}
        onChange={set('first_due_on')}
      />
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
      <ShortChoice
        legend="Catégorie de dépense"
        name="category_id"
        value={form.category_id}
        onChange={set('category_id')}
        options={view.categories.map((c) => ({ value: c.id, label: c.name }))}
      />
      <ShortChoice
        legend="Pôle"
        name="department_id"
        value={form.department_id}
        onChange={set('department_id')}
        options={view.departments.map((d) => ({ value: d.id, label: d.name }))}
      />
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
      <Why
        placeholder="Ex. : bail signé pour trois ans"
        value={form.rationale}
        onChange={set('rationale')}
      />
      <Optional label="Ajouter une date limite de résiliation" testId="commitment-termination">
        <DateField
          label="Résilier avant le"
          name="termination_deadline"
          min={form.first_due_on}
          value={form.termination_deadline}
          onChange={set('termination_deadline')}
        />
        <label>
          Demander « Toujours utile ? », jours avant
          <input
            type="number"
            min={1}
            max={365}
            value={form.reminder_days}
            onChange={(e) => set('reminder_days')(e.target.value)}
            name="reminder_days"
          />
        </label>
      </Optional>
      <FormFoot
        outcome="Chaque échéance créera une dépense à valider."
        submit="Créer l'engagement"
        testId="commitment-create-submit"
      />
    </form>
  )
}
