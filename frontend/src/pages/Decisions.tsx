import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  confirmDecision,
  fetchCapital,
  fetchDecisions,
  fetchRightOptions,
  fetchDepartments,
  fetchDirectory,
  fetchDividends,
  fetchAccount,
  fetchPendingPeople,
  fetchStatutes,
  recordDecision,
  type CapitalMovement,
  type DecisionItem,
  type Department,
  type PendingPerson,
  type Person,
  unavailable,
} from '../api'
import {
  DECISION_FORMS,
  DECISION_LINKS,
  capacityLabel,
  functionLabel,
  PERMISSION_LABELS,
  statuteLabel,
} from '../labels'
import DecisionDetails from '../components/DecisionDetails'
import DeedButton from '../components/DeedButton'
import { Choice, DateField, FormFoot } from '../components/Fields'
import FilteredList from '../components/FilteredList'
import Icon from '../components/Icon'
import NewItem from '../components/NewItem'
import { detailsBody, NO_DETAILS } from '../decisionDetails'
import Help from '../components/Help'
import { formatDay, formatXaf, isoToday } from '../format'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

type Target = { type: 'statutory_change' | 'dividend_distribution'; id: string; label: string }

// Registre des décisions, version minimale (#17, ADR-0017) : les décisions sont prises hors de
// Jini, qui les inscrit. Inscrite par le Président, une décision prend effet tout de suite ; par la
// finance, à la confirmation du Président. Effet possible : lever ou annuler un mouvement de capital
// suspendu par une opposition.

const LIFTED = "Un nouveau délai d'opposition s'ouvre ; les fondateurs sont prévenus."

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.code === 'decision_in_future') return 'Une décision ne peut pas être datée du futur.'
    if (error.code === 'movement_not_suspended') return "Ce mouvement n'est pas suspendu."
    if (error.code === 'target_not_suspended') return "Cet élément n'est pas suspendu."
    if (error.code === 'department_required') return 'Un responsable de pôle a un pôle.'
    if (error.status === 403)
      return 'Le Président ou la finance inscrivent (la présidence : un fondateur).'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | {
      type: 'ready'
      decisions: DecisionItem[]
      suspended: CapitalMovement[]
      targets: Target[]
      people: Person[]
      departments: Department[]
      pending: PendingPerson[]
      canWrite: boolean
    }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

async function load(signal?: AbortSignal) {
  const [decisions, capital, statutes, dividends, people, departments, pending, account] =
    await Promise.all([
      fetchDecisions(signal),
      fetchCapital(signal).catch(() => null),
      fetchStatutes(signal).catch(() => null),
      fetchDividends(signal).catch(() => null),
      fetchDirectory(signal).catch(() => []),
      fetchDepartments(signal).catch(() => []),
      fetchPendingPeople(signal).catch(() => []),
      fetchAccount(signal).catch(() => null),
    ])
  const suspended = capital?.movements.filter((m) => m.status === 'suspended') ?? []
  // Valeurs statutaires et distributions suspendues : une décision les lève ou les annule.
  const targets: Target[] = [
    ...(statutes?.changes ?? [])
      .filter((c) => c.status === 'suspended')
      .map((c) => ({
        type: 'statutory_change' as const,
        id: c.id,
        label: `${statuteLabel(c.key)} : ${c.value}`,
      })),
    ...(dividends?.distributions ?? [])
      .filter((d) => d.status === 'suspended')
      .map((d) => ({
        type: 'dividend_distribution' as const,
        id: d.id,
        label: `Dividendes ${d.fiscal_year} : ${formatXaf(d.amount_xaf)}`,
      })),
  ]
  return {
    decisions,
    suspended,
    targets,
    people,
    departments,
    pending,
    canWrite: account?.permissions.includes('templates.use') ?? false,
  }
}

export default function Decisions() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
      .then((data) => setState({ type: 'ready', ...data }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(unavailable(error))
      })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      setState({ type: 'ready', ...(await load()) })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Décisions"
        help={<Help section="decisions" />}
        lead="Ce qui a été décidé, par qui, et pourquoi."
        action={
          state.type === 'ready' && (
            <NewItem
              label="Nouvelle décision"
              testId="decision-new"
              done="La décision est bien enregistrée."
              failure={failure}
            >
              {(closing) => (
                <RecordForm
                  suspended={state.suspended}
                  targets={state.targets}
                  people={state.people}
                  departments={state.departments}
                  pending={state.pending}
                  onSubmit={closing((body: Record<string, unknown>) =>
                    run(() => recordDecision(body)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Les décisions ne vous sont pas ouvertes.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="decision-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.decisions.length === 0 && <p>Aucune décision pour l'instant.</p>}
          {state.decisions.length > 0 && (
            <div className="panel">
              <FilteredList
                rows={state.decisions}
                text={(d) => `${d.title} ${d.summary}`}
                placeholder="Chercher une décision"
                all="Toutes"
                kinds={[
                  { key: 'effective', label: 'En vigueur', keeps: (d) => d.effective },
                  { key: 'pending', label: 'À confirmer', keeps: (d) => !d.effective },
                ]}
                label="Filtrer par état"
                testId="decision-filters"
                listTestId="decisions"
              >
                {(d) => (
                  <RecordRow
                    key={d.id}
                    testId="decision"
                    title={d.title}
                    note={d.summary}
                    dateLabel="Prise le"
                    date={formatDay(d.decided_on)}
                    status={standing(d.effective)}
                    onOpen={() => setOpenId(d.id)}
                  />
                )}
              </FilteredList>
            </div>
          )}
          {state.decisions
            .filter((d) => d.id === openId)
            .map((d) => (
              <RecordSheet
                key={d.id}
                testId="decision-sheet"
                title={d.title}
                status={standing(d.effective)}
                failure={failure}
                onClose={() => setOpenId(null)}
                facts={[
                  ['Décision', d.summary],
                  ['Date', formatDay(d.decided_on)],
                  ['Forme', d.form ? (DECISION_FORMS[d.form] ?? d.form) : null],
                  ['Motifs', d.grounds],
                  ['Participants', (d.participants ?? []).join(', ')],
                  ['Inscrite par', d.recorded_by],
                  [
                    'Se rattache à',
                    (d.links ?? [])
                      .map((l) => `${DECISION_LINKS[l.target_type] ?? ''} : ${l.label}`)
                      .join(', '),
                  ],
                  ['Effet', effects(d)],
                ]}
                actions={
                  d.can_confirm && (
                    <button
                      type="button"
                      className="button"
                      onClick={() => void run(() => confirmDecision(d.id))}
                      data-testid="decision-confirm"
                    >
                      Confirmer la décision
                    </button>
                  )
                }
              >
                <div className="tags">
                  {(d.appointments ?? []).map((a, index) => (
                    <span key={index} className="pill info" data-testid="decision-appointment">
                      {a.kind === 'appoint' && `${a.person} : ${functionLabel(a.function ?? '')}`}
                      {a.kind === 'end_function' &&
                        `${a.person} : fin de ${functionLabel(a.function ?? '')}`}
                      {a.kind === 'grant_capacity' &&
                        `${a.person} : ${capacityLabel(a.capacity ?? '')}`}
                      {a.kind === 'end_capacity' &&
                        `${a.person} : fin de la qualité ${capacityLabel(a.capacity ?? '')}`}
                    </span>
                  ))}
                  {(d.rights ?? []).map((r, index) => (
                    <span key={`r-${index}`} className="pill info" data-testid="decision-right">
                      {r.granted ? 'Donne' : 'Retire'} à {roleLabel(r.role)} :{' '}
                      {PERMISSION_LABELS[r.permission] ?? r.permission}
                    </span>
                  ))}
                </div>
                {state.canWrite && (
                  <DeedButton code="proces_verbal" sourceId={d.id} label="Créer le procès-verbal" />
                )}
              </RecordSheet>
            ))}
        </>
      )}
    </main>
  )
}

function standing(effective: boolean): { label: string; tone: string } {
  return effective ? { label: 'En vigueur', tone: 'ok' } : { label: 'À confirmer', tone: 'attente' }
}

// Ce que la décision change sur un mouvement, une valeur statutaire ou une distribution.
function effects(d: DecisionItem): string {
  const verb = (outcome: string) => (outcome === 'lift' ? 'Lève' : 'Annule')
  const target =
    d.target_type === 'statutory_change'
      ? 'une valeur statutaire suspendue'
      : 'une distribution suspendue'
  return [
    d.capital_outcome && `${verb(d.capital_outcome)} un mouvement suspendu`,
    d.target_outcome && `${verb(d.target_outcome)} ${target}`,
  ]
    .filter(Boolean)
    .join('. ')
}

type Appointment = { kind: string; person_id: string; role: string; department_id: string }

const ROLES = [
  { value: 'president', label: 'Président' },
  { value: 'finance', label: 'Finance' },
  { value: 'department_head', label: 'Responsable de pôle' },
  { value: 'general_manager', label: 'Directeur général' },
]
const CAPACITIES = [
  { value: 'founder', label: 'Fondateur' },
  { value: 'external_shareholder', label: 'Associé extérieur' },
]

// Un rôle : une fonction ou une qualité.
function roleLabel(role: string): string {
  return role === 'founder' || role === 'external_shareholder'
    ? capacityLabel(role)
    : functionLabel(role)
}

function RecordForm({
  suspended,
  targets,
  people,
  departments,
  pending,
  onSubmit,
}: {
  suspended: CapitalMovement[]
  targets: Target[]
  people: Person[]
  departments: Department[]
  // Inscrits par un lien, sans rôle : seule une décision leur en donne un.
  pending: PendingPerson[]
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [details, setDetails] = useState(NO_DETAILS)
  const [target, setTarget] = useState('')
  const [targetOutcome, setTargetOutcome] = useState('lift')
  const [appointments, setAppointments] = useState<Appointment[]>([])
  // Droits d'un rôle : la décision attend toujours la confirmation d'un fondateur.
  const [rights, setRights] = useState<{ role: string; permission: string; granted: boolean }[]>([])
  const [options, setOptions] = useState<{ roles: string[]; permissions: string[] }>({
    roles: [],
    permissions: [],
  })
  useEffect(() => {
    const controller = new AbortController()
    show(() => fetchRightOptions(controller.signal), setOptions).catch(() => undefined)
    return () => controller.abort()
  }, [])
  const change = (index: number, patch: Partial<Appointment>) =>
    setAppointments(appointments.map((a, i) => (i === index ? { ...a, ...patch } : a)))
  const [form, setForm] = useState(() => ({
    decided_on: isoToday(),
    title: '',
    summary: '',
    capital_movement_id: '',
    capital_outcome: 'lift',
  }))
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const body: Record<string, unknown> = {
      decided_on: form.decided_on,
      title: form.title,
      summary: form.summary,
      ...detailsBody(details),
    }
    if (form.capital_movement_id) {
      body.capital_movement_id = form.capital_movement_id
      body.capital_outcome = form.capital_outcome
    }
    const chosen = targets.find((t) => t.id === target)
    if (chosen) {
      body.target_type = chosen.type
      body.target_id = chosen.id
      body.target_outcome = targetOutcome
    }
    body.rights = rights.filter((r) => r.role && r.permission)
    body.appointments = appointments
      .filter((a) => a.person_id && a.role)
      .map((a) =>
        a.kind.endsWith('capacity')
          ? { kind: a.kind, person_id: a.person_id, capacity: a.role }
          : {
              kind: a.kind,
              person_id: a.person_id,
              function: a.role,
              department_id: a.department_id || null,
            },
      )
    if (await onSubmit(body)) {
      setForm({ ...form, title: '', summary: '', capital_movement_id: '' })
      setAppointments([])
      setDetails(NO_DETAILS)
      setTarget('')
    }
  }

  return (
    <form className="form" onSubmit={submit} data-testid="decision-record">
      <h2>Nouvelle décision</h2>
      <label className="lead-field">
        Intitulé
        <input
          required
          minLength={3}
          maxLength={200}
          placeholder="Ex. : achat de deux véhicules"
          value={form.title}
          onChange={(e) => set('title')(e.target.value)}
          name="title"
          data-first
        />
      </label>
      <label>
        Ce qui a été décidé
        <textarea
          required
          minLength={3}
          maxLength={2000}
          value={form.summary}
          onChange={(e) => set('summary')(e.target.value)}
          name="summary"
        />
      </label>
      <DateField
        label="Prise le"
        required
        max={isoToday()}
        value={form.decided_on}
        onChange={set('decided_on')}
      />
      <small>
        Pas de donnée personnelle inutile : ce texte est conservé dans le journal d'audit chaîné.
      </small>
      <DecisionDetails people={people} value={details} onChange={setDetails} />
      {suspended.length > 0 && (
        <>
          <label>
            Mouvement suspendu concerné
            <select
              value={form.capital_movement_id}
              onChange={(e) => set('capital_movement_id')(e.target.value)}
            >
              <option value="">Aucun</option>
              {suspended.map((m) => (
                <option key={m.id} value={m.id}>
                  {formatDay(m.occurred_on)} · {m.shares} actions · {m.rationale}
                </option>
              ))}
            </select>
          </label>
          {form.capital_movement_id && (
            <Choice
              legend="Issue"
              name="capital_outcome"
              cards
              value={form.capital_outcome}
              onChange={set('capital_outcome')}
              options={[
                { value: 'lift', label: 'Lever la suspension', help: LIFTED },
                { value: 'cancel', label: 'Annuler le mouvement' },
              ]}
            />
          )}
        </>
      )}
      {targets.length > 0 && (
        <>
          <label>
            Valeur statutaire ou distribution suspendue
            <select
              name="target"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              data-testid="decision-target"
            >
              <option value="">Aucune</option>
              {targets.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          {target && (
            <Choice
              legend="Issue"
              name="target_outcome"
              cards
              value={targetOutcome}
              onChange={setTargetOutcome}
              options={[
                { value: 'lift', label: 'Lever la suspension', help: LIFTED },
                { value: 'cancel', label: 'Annuler' },
              ]}
            />
          )}
        </>
      )}
      <fieldset className="appointments" data-testid="decision-appointments">
        <legend>Fonctions et qualités prévues par la décision</legend>
        <small>
          La présidence est inscrite par un fondateur et confirmée par un autre fondateur ; les
          autres décisions inscrites par la finance attendent le Président.
        </small>
        {appointments.map((a, index) => (
          <div key={index} className="actions">
            <select
              aria-label="Nature"
              value={a.kind}
              onChange={(e) => change(index, { kind: e.target.value, role: '' })}
            >
              <option value="appoint">Nomme</option>
              <option value="end_function">Met fin à la fonction</option>
              <option value="grant_capacity">Donne la qualité</option>
              <option value="end_capacity">Retire la qualité</option>
            </select>
            <select
              aria-label="Personne"
              name="person"
              value={a.person_id}
              onChange={(e) => change(index, { person_id: e.target.value })}
            >
              <option value="">Personne</option>
              {people.map((p) => (
                <option key={p.user_id} value={p.user_id}>
                  {p.given_name} {p.family_name}
                </option>
              ))}
              {pending.length > 0 && (
                <optgroup label="Inscrits, en attente d'un rôle">
                  {pending.map((p) => (
                    <option key={p.user_id} value={p.user_id}>
                      {p.name}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
            <select
              aria-label="Fonction ou qualité"
              name="role"
              value={a.role}
              onChange={(e) => change(index, { role: e.target.value })}
            >
              <option value="">{a.kind.endsWith('capacity') ? 'Qualité' : 'Fonction'}</option>
              {(a.kind.endsWith('capacity') ? CAPACITIES : ROLES).map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
            {a.role === 'department_head' && (
              <select
                aria-label="Pôle"
                value={a.department_id}
                onChange={(e) => change(index, { department_id: e.target.value })}
              >
                <option value="">Pôle</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={() => setAppointments(appointments.filter((_, i) => i !== index))}
            >
              Retirer
            </button>
          </div>
        ))}
        <button
          type="button"
          className="add-link button"
          data-testid="decision-add-appointment"
          onClick={() =>
            setAppointments([
              ...appointments,
              { kind: 'appoint', person_id: '', role: '', department_id: '' },
            ])
          }
        >
          <Icon name="plus" />
          Ajouter une nomination ou une qualité
        </button>
      </fieldset>
      {options.roles.length > 0 && (
        <fieldset className="appointments" data-testid="decision-rights">
          <legend>Droits d'un rôle (confirmation d'un fondateur exigée)</legend>
          {rights.map((r, index) => (
            <div key={index} className="actions">
              <select
                value={r.granted ? 'grant' : 'remove'}
                onChange={(e) =>
                  setRights(
                    rights.map((x, i) =>
                      i === index ? { ...x, granted: e.target.value === 'grant' } : x,
                    ),
                  )
                }
              >
                <option value="grant">Donner</option>
                <option value="remove">Retirer</option>
              </select>
              <select
                value={r.permission}
                data-testid="decision-right-permission"
                onChange={(e) =>
                  setRights(
                    rights.map((x, i) => (i === index ? { ...x, permission: e.target.value } : x)),
                  )
                }
              >
                <option value="">Droit…</option>
                {options.permissions.map((p) => (
                  <option key={p} value={p}>
                    {PERMISSION_LABELS[p] ?? p}
                  </option>
                ))}
              </select>
              <select
                value={r.role}
                data-testid="decision-right-role"
                onChange={(e) =>
                  setRights(
                    rights.map((x, i) => (i === index ? { ...x, role: e.target.value } : x)),
                  )
                }
              >
                <option value="">au rôle…</option>
                {options.roles.map((role) => (
                  <option key={role} value={role}>
                    {roleLabel(role)}
                  </option>
                ))}
              </select>
              <button type="button" onClick={() => setRights(rights.filter((_, i) => i !== index))}>
                Retirer
              </button>
            </div>
          ))}
          <button
            type="button"
            className="add-link button"
            data-testid="decision-add-right"
            onClick={() => setRights([...rights, { role: '', permission: '', granted: true }])}
          >
            <Icon name="plus" />
            Ajouter un droit
          </button>
        </fieldset>
      )}
      <FormFoot
        outcome="Inscrite par le Président, elle prend effet tout de suite ; par la finance, à sa confirmation."
        submit="Inscrire la décision"
        testId="decision-submit"
      />
    </form>
  )
}
