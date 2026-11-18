import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  confirmDecision,
  fetchCapital,
  fetchDecisions,
  fetchRightOptions,
  fetchDepartments,
  fetchDirectory,
  fetchObjectives,
  fetchPendingPeople,
  fetchDividends,
  fetchStatutes,
  NotSignedInError,
  recordDecision,
  type CapitalMovement,
  type DecisionItem,
  type Department,
  type Person,
} from '../api'
import { capacityLabel, functionLabel, PERMISSION_LABELS, statuteLabel } from '../labels'
import Help from '../components/Help'

type Target = { type: 'statutory_change' | 'dividend_distribution'; id: string; label: string }

// Registre des décisions, version minimale (#17, ADR-0017) : les décisions sont prises hors de
// Jini, qui les inscrit. Inscrite par le Président, une décision prend effet tout de suite ; par la
// finance, à la confirmation du Président. Effet possible : lever ou annuler un mouvement de capital
// suspendu par une opposition.

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'decision_in_future') return 'Une décision ne peut pas être datée du futur.'
    if (error.code === 'movement_not_suspended') return "Ce mouvement n'est pas suspendu."
    if (error.code === 'target_not_suspended') return "Cet élément n'est pas suspendu."
    if (error.code === 'department_required') return 'Un responsable de pôle a un pôle.'
    if (error.status === 403)
      return 'Le Président ou la finance inscrivent (la présidence : un fondateur).'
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
    }
  | { type: 'signed-out' }
  | { type: 'error' }

async function load(signal?: AbortSignal) {
  const [decisions, capital, statutes, dividends, people, departments] = await Promise.all([
    fetchDecisions(signal),
    fetchCapital(signal).catch(() => null),
    fetchStatutes(signal).catch(() => null),
    fetchDividends(signal).catch(() => null),
    Promise.all([
      fetchDirectory(signal).catch(() => []),
      fetchPendingPeople(signal).catch(() => []),
    ]).then(([active, pending]) => [
      ...active,
      ...pending.map((p) => ({
        user_id: p.user_id,
        given_name: p.name,
        family_name: '(inscription en attente)',
        functions: [],
      })),
    ]),
    fetchDepartments(signal).catch(() => []),
  ])
  const suspended = capital?.movements.filter((m) => m.status === 'suspended') ?? []
  // Valeurs statutaires et distributions suspendues : une décision les lève ou les annule.
  const targets: Target[] = [
    ...(statutes?.changes ?? [])
      .filter((c) => c.status === 'suspended')
      .map((c) => ({
        type: 'statutory_change' as const,
        id: c.id,
        label: `${statuteLabel(c.key)} : ${c.value}`,
      })),
    ...(dividends?.distributions ?? [])
      .filter((d) => d.status === 'suspended')
      .map((d) => ({
        type: 'dividend_distribution' as const,
        id: d.id,
        label: `Dividendes ${d.fiscal_year} : ${d.amount_xaf} XAF`,
      })),
  ]
  return { decisions, suspended, targets, people, departments }
}

export default function Decisions() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
      .then((data) => setState({ type: 'ready', ...data }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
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
      <p>
        <a href="/account">← Mon compte</a>
      </p>
      <h1>
        Décisions <Help section="decisions" />
      </h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="decision-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <ul className="list movements" data-testid="decisions">
            {state.decisions.map((d) => (
              <li key={d.id} data-testid="decision" data-effective={d.effective}>
                <div>
                  <strong>{d.title}</strong> · {d.decided_on} · inscrite par {d.recorded_by}
                  {!d.effective && ' · en attente de confirmation'}
                  {d.capital_outcome &&
                    ` · ${d.capital_outcome === 'lift' ? 'lève' : 'annule'} un mouvement suspendu`}
                  {d.target_outcome &&
                    ` · ${d.target_outcome === 'lift' ? 'lève' : 'annule'} ${
                      d.target_type === 'statutory_change'
                        ? 'une valeur statutaire suspendue'
                        : 'une distribution suspendue'
                    }`}
                  {(d.appointments ?? []).map((a, index) => (
                    <span key={index} className="pill info" data-testid="decision-appointment">
                      {a.kind === 'appoint' && `${a.person} : ${functionLabel(a.function ?? '')}`}
                      {a.kind === 'end_function' &&
                        `${a.person} : fin de ${functionLabel(a.function ?? '')}`}
                      {a.kind === 'grant_capacity' &&
                        `${a.person} : ${capacityLabel(a.capacity ?? '')}`}
                      {a.kind === 'end_capacity' &&
                        `${a.person} : fin de la qualité ${capacityLabel(a.capacity ?? '')}`}
                    </span>
                  ))}
                  {(d.rights ?? []).map((r, index) => (
                    <span key={`r-${index}`} className="pill info" data-testid="decision-right">
                      {r.granted ? 'Donne' : 'Retire'} à {roleLabel(r.role)} :{' '}
                      {PERMISSION_LABELS[r.permission] ?? r.permission}
                    </span>
                  ))}
                  {(d.links ?? []).map((l) => (
                    <span key={l.target_id} className="pill" data-testid="decision-link">
                      {LINK_LABELS[l.target_type] ?? l.target_type} : {l.label}
                    </span>
                  ))}
                  <br />
                  <small>{d.summary}</small>
                  {(d.form || d.grounds || (d.participants ?? []).length > 0) && (
                    <details>
                      <summary>Registre</summary>
                      <small>
                        {d.form && (
                          <>
                            Forme : {FORM_LABELS[d.form] ?? d.form}
                            <br />
                          </>
                        )}
                        {d.grounds && (
                          <>
                            Motifs : {d.grounds}
                            <br />
                          </>
                        )}
                        {(d.participants ?? []).length > 0 && (
                          <>Participants : {(d.participants ?? []).join(', ')}</>
                        )}
                      </small>
                    </details>
                  )}
                </div>
                {d.can_confirm && (
                  <button
                    type="button"
                    className="button"
                    onClick={() => void run(() => confirmDecision(d.id))}
                    data-testid="decision-confirm"
                  >
                    Confirmer
                  </button>
                )}
              </li>
            ))}
          </ul>
          <RecordForm
            suspended={state.suspended}
            targets={state.targets}
            people={state.people}
            departments={state.departments}
            onSubmit={(body) => run(() => recordDecision(body))}
          />
        </>
      )}
    </main>
  )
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

const FORM_LABELS: Record<string, string> = {
  assembly: 'Assemblée',
  written_consultation: 'Consultation écrite',
  unanimous_act: 'Acte signé par tous les associés',
  president: 'Décision du Président',
}
const LINK_LABELS: Record<string, string> = {
  objective: 'Objectif',
  asset: 'Bien',
  signature_request: 'Signature',
  vault_document: 'Document',
}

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
  onSubmit,
}: {
  suspended: CapitalMovement[]
  targets: Target[]
  people: Person[]
  departments: Department[]
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [target, setTarget] = useState('')
  const [targetOutcome, setTargetOutcome] = useState('lift')
  const [appointments, setAppointments] = useState<Appointment[]>([])
  // Registre complet (#17) : forme, motifs, participants, liens.
  const [decisionForm, setDecisionForm] = useState('')
  const [grounds, setGrounds] = useState('')
  const [participantIds, setParticipantIds] = useState<string[]>([])
  const [guests, setGuests] = useState('')
  const [objectiveLinks, setObjectiveLinks] = useState<{ id: string; title: string }[]>([])
  const [linked, setLinked] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    fetchObjectives(controller.signal)
      .then((view) => setObjectiveLinks(view.objectives.map((o) => ({ id: o.id, title: o.title }))))
      .catch(() => undefined)
    return () => controller.abort()
  }, [])
  // Droits d'un rôle : la décision attend toujours la confirmation d'un fondateur.
  const [rights, setRights] = useState<{ role: string; permission: string; granted: boolean }[]>([])
  const [options, setOptions] = useState<{ roles: string[]; permissions: string[] }>({
    roles: [],
    permissions: [],
  })
  useEffect(() => {
    const controller = new AbortController()
    fetchRightOptions(controller.signal)
      .then(setOptions)
      .catch(() => undefined)
    return () => controller.abort()
  }, [])
  const change = (index: number, patch: Partial<Appointment>) =>
    setAppointments(appointments.map((a, i) => (i === index ? { ...a, ...patch } : a)))
  const [form, setForm] = useState(() => ({
    decided_on: new Date().toISOString().slice(0, 10),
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
    if (decisionForm) body.form = decisionForm
    if (grounds.trim()) body.grounds = grounds.trim()
    body.participants = [
      ...participantIds.map((id) => ({ user_id: id })),
      ...guests
        .split(',')
        .map((g) => g.trim())
        .filter(Boolean)
        .map((name) => ({ name })),
    ]
    body.links = linked ? [{ target_type: 'objective', target_id: linked }] : []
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
      setTarget('')
    }
  }

  return (
    <form className="form" onSubmit={submit} data-testid="decision-record">
      <h2>Inscrire une décision</h2>
      <label>
        Date de la décision
        <input
          type="date"
          required
          value={form.decided_on}
          onChange={(e) => set('decided_on')(e.target.value)}
        />
      </label>
      <label>
        Intitulé
        <input
          required
          minLength={3}
          maxLength={200}
          value={form.title}
          onChange={(e) => set('title')(e.target.value)}
          name="title"
        />
      </label>
      <label>
        Décision
        <textarea
          required
          minLength={3}
          maxLength={2000}
          value={form.summary}
          onChange={(e) => set('summary')(e.target.value)}
          name="summary"
        />
      </label>
      <small>
        Pas de donnée personnelle inutile : ce texte est conservé dans le journal d'audit chaîné.
      </small>
      <label>
        Forme de la décision
        <select value={decisionForm} onChange={(e) => setDecisionForm(e.target.value)}>
          <option value="">Non précisée</option>
          {Object.entries(FORM_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Motifs (facultatif)
        <textarea
          maxLength={2000}
          value={grounds}
          data-testid="decision-grounds"
          onChange={(e) => setGrounds(e.target.value)}
        />
      </label>
      <details>
        <summary>Participants ({participantIds.length + (guests.trim() ? 1 : 0)})</summary>
        {people.map((p) => (
          <label key={p.user_id} className="check">
            <input
              type="checkbox"
              checked={participantIds.includes(p.user_id)}
              onChange={(e) =>
                setParticipantIds(
                  e.target.checked
                    ? [...participantIds, p.user_id]
                    : participantIds.filter((x) => x !== p.user_id),
                )
              }
            />{' '}
            {p.given_name} {p.family_name}
          </label>
        ))}
        <label>
          Autres participants (séparés par des virgules)
          <input value={guests} maxLength={500} onChange={(e) => setGuests(e.target.value)} />
        </label>
      </details>
      {objectiveLinks.length > 0 && (
        <label>
          Objectif lié (facultatif)
          <select value={linked} onChange={(e) => setLinked(e.target.value)}>
            <option value="">Aucun</option>
            {objectiveLinks.map((o) => (
              <option key={o.id} value={o.id}>
                {o.title}
              </option>
            ))}
          </select>
        </label>
      )}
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
                  {m.occurred_on} · {m.shares} actions · {m.rationale}
                </option>
              ))}
            </select>
          </label>
          {form.capital_movement_id && (
            <label>
              Issue
              <select
                value={form.capital_outcome}
                onChange={(e) => set('capital_outcome')(e.target.value)}
              >
                <option value="lift">Lever la suspension (le délai reprend)</option>
                <option value="cancel">Annuler le mouvement</option>
              </select>
            </label>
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
            <label>
              Issue
              <select value={targetOutcome} onChange={(e) => setTargetOutcome(e.target.value)}>
                <option value="lift">Lever la suspension (le délai reprend)</option>
                <option value="cancel">Annuler</option>
              </select>
            </label>
          )}
        </>
      )}
      <fieldset className="appointments" data-testid="decision-appointments">
        <legend>Fonctions et qualités prévues par la décision</legend>
        <small>
          La présidence est inscrite par un fondateur et confirmée par un autre fondateur ; les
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
          data-testid="decision-add-appointment"
          onClick={() =>
            setAppointments([
              ...appointments,
              { kind: 'appoint', person_id: '', role: '', department_id: '' },
            ])
          }
        >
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
            data-testid="decision-add-right"
            onClick={() => setRights([...rights, { role: '', permission: '', granted: true }])}
          >
            Ajouter un droit
          </button>
        </fieldset>
      )}
      <button type="submit" className="button">
        Inscrire
      </button>
    </form>
  )
}
