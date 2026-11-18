import { useEffect, useState, type FormEvent } from 'react'

import {
  addObjectiveItem,
  ApiError,
  changeObjectiveItemStatus,
  changeObjectivePriority,
  changeObjectiveStatus,
  createObjective,
  fetchObjectives,
  NotSignedInError,
  type ObjectiveItem,
  type ObjectiveView,
} from '../api'
import { OBJECTIVE_LABELS } from '../labels'
import Help from '../components/Help'

// Objectifs (SPEC §6.G) : statut et priorité affichés, pôles concernés, déclinaisons et
// avancement, confidentialité, historique de chaque modification. L'objectif global est vu de
// tous, ses détails par le porteur, la direction et les fondateurs ; le porteur et la direction
// modifient ; pas d'objectifs par pôle pour l'instant (porteur, 18/11/2026). L'abandon exige un
// pourquoi.

const STATUSES = ['to_do', 'in_progress', 'blocked', 'achieved', 'abandoned']
const PRIORITIES = ['low', 'medium', 'high', 'urgent']
const TONE: Record<string, string> = {
  achieved: 'ok',
  in_progress: 'info',
  blocked: 'ko',
  abandoned: 'ko',
  to_do: 'attente',
}
const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'objective_status_refused')
      return 'Statut impossible : abandon motivé ; un objectif atteint ou abandonné est figé.'
    if (error.status === 403) return 'Seuls le porteur et les pôles concernés modifient.'
    if (error.status === 422) return 'Vérifiez les champs : intitulé et pourquoi.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: ObjectiveView }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function Objectives() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchObjectives(controller.signal)
      .then((view) => setState({ type: 'ready', view }))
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
      setState({ type: 'ready', view: await fetchObjectives() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <h1>
        Objectifs <Help section="objectifs" />
      </h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="objective-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.view.objectives.length === 0 && <p>Aucun objectif visible.</p>}
          <ul className="list" data-testid="objectives">
            {state.view.objectives.map((o) => (
              <Objective key={o.id} objective={o} run={run} />
            ))}
          </ul>
          {state.view.can_create && (
            <CreateForm view={state.view} onSubmit={(body) => run(() => createObjective(body))} />
          )}
        </>
      )}
    </main>
  )
}

// Avancement (indicateur visuel, porteur 18/11/2026) : une jauge sobre, la valeur toujours
// écrite à côté (jamais la couleur seule).
function Progress({ value }: { value: number }) {
  const clamped = Math.max(0, Math.min(100, value))
  return (
    <div className="meter" title={`Avancement : ${clamped} %`}>
      <div
        className="meter-track"
        role="progressbar"
        aria-label="Avancement"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={clamped}
      >
        <div className="meter-fill" style={{ width: `${clamped}%` }} />
      </div>
      <span className="meter-value" data-testid="objective-progress">
        {clamped} %
      </span>
    </div>
  )
}

function Objective({
  objective,
  run,
}: {
  objective: ObjectiveView['objectives'][number]
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [status, setStatus] = useState(objective.status)
  const [reason, setReason] = useState('')
  const [item, setItem] = useState('')
  const final = objective.status === 'achieved' || objective.status === 'abandoned'
  return (
    <li
      data-testid="objective"
      className={`etat-${TONE[objective.status] === 'info' ? 'attente' : (TONE[objective.status] ?? 'attente')}`}
      style={{ display: 'block' }}
    >
      <div>
        <strong>{objective.title}</strong>{' '}
        <span className={`pill ${TONE[objective.status] ?? ''}`} data-testid="objective-status">
          {OBJECTIVE_LABELS[objective.status]}
        </span>{' '}
        <span className="pill">{OBJECTIVE_LABELS[objective.priority]}</span>
        <br />
        <small>
          Porteur : {objective.owner} · {OBJECTIVE_LABELS[objective.confidentiality]}
          {objective.details && objective.rationale && ` · pourquoi : ${objective.rationale}`}
        </small>
        {objective.progress !== null && <Progress value={Number(objective.progress)} />}
      </div>
      {objective.items.length > 0 && (
        <ul className="items">
          {objective.items.map((i) => (
            <Item key={i.id} item={i} editable={objective.can_edit} run={run} />
          ))}
        </ul>
      )}
      {objective.can_edit && !final && (
        <div className="actions" data-testid="objective-edit">
          <select
            name="status"
            aria-label="Statut"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {OBJECTIVE_LABELS[s]}
              </option>
            ))}
          </select>
          <input
            name="reason"
            placeholder="Pourquoi (obligatoire pour un abandon)"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <button
            type="button"
            className="button"
            data-testid="objective-status-submit"
            onClick={() =>
              void run(() =>
                changeObjectiveStatus(objective.id, { status, reason: reason || null }),
              )
            }
          >
            Enregistrer le statut
          </button>
          <select
            name="priority"
            aria-label="Priorité"
            value={objective.priority}
            onChange={(e) =>
              void run(() => changeObjectivePriority(objective.id, { priority: e.target.value }))
            }
          >
            {PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {OBJECTIVE_LABELS[p]}
              </option>
            ))}
          </select>
        </div>
      )}
      {objective.can_edit && !final && (
        <form
          className="actions"
          onSubmit={(event) => {
            event.preventDefault()
            void run(() => addObjectiveItem(objective.id, { title: item })).then(
              (ok) => ok && setItem(''),
            )
          }}
        >
          <input
            name="item"
            placeholder="Nouvelle déclinaison"
            required
            minLength={3}
            value={item}
            onChange={(e) => setItem(e.target.value)}
          />
          <button type="submit" className="button secondary" data-testid="objective-item-add">
            Ajouter
          </button>
        </form>
      )}
      {objective.history.length > 0 && (
        <details>
          <summary>Historique ({objective.history.length})</summary>
          <ul>
            {objective.history.map((h, index) => (
              <li key={index}>
                <small>
                  {DATE.format(new Date(h.occurred_at))} · {h.actor} ·{' '}
                  {h.item ? `${h.item} : ` : ''}
                  {OBJECTIVE_LABELS[h.value] ?? h.value}
                  {h.reason ? ` · ${h.reason}` : ''}
                </small>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  )
}

function Item({
  item,
  editable,
  run,
}: {
  item: ObjectiveItem
  editable: boolean
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const final = item.status === 'achieved' || item.status === 'abandoned'
  return (
    <li data-testid="objective-item">
      {item.title} ·{' '}
      <span className={`pill ${TONE[item.status] ?? ''}`}>{OBJECTIVE_LABELS[item.status]}</span>
      {editable && !final && (
        <button
          type="button"
          data-testid="objective-item-done"
          onClick={() =>
            void run(() => changeObjectiveItemStatus(item.id, { status: 'achieved', reason: null }))
          }
        >
          Atteinte
        </button>
      )}
    </li>
  )
}

function CreateForm({
  view,
  onSubmit,
}: {
  view: ObjectiveView
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const initial = () => ({
    title: '',
    rationale: '',
    confidentiality: 'all',
    priority: 'medium',
    owner_id: '',
    department_ids: [] as string[],
    items: '',
  })
  const [form, setForm] = useState(initial)

  async function submit(event: FormEvent) {
    event.preventDefault()
    const ok = await onSubmit({
      title: form.title,
      rationale: form.rationale,
      confidentiality: form.confidentiality,
      priority: form.priority,
      owner_id: form.owner_id || null,
      department_ids: form.department_ids,
      items: form.items
        .split('\n')
        .map((line) => line.trim())
        .filter((line) => line.length >= 3),
    })
    if (ok) setForm(initial())
  }

  return (
    <form className="form" onSubmit={submit} data-testid="objective-create">
      <h2 style={{ margin: 0 }}>Nouvel objectif</h2>
      <label>
        Intitulé
        <input
          name="title"
          required
          minLength={3}
          value={form.title}
          onChange={(e) => setForm({ ...form, title: e.target.value })}
        />
      </label>
      <label>
        Pourquoi (impact attendu)
        <input
          name="rationale"
          required
          minLength={3}
          value={form.rationale}
          onChange={(e) => setForm({ ...form, rationale: e.target.value })}
        />
      </label>
      <label>
        Priorité
        <select
          name="priority"
          value={form.priority}
          onChange={(e) => setForm({ ...form, priority: e.target.value })}
        >
          {PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {OBJECTIVE_LABELS[p]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Confidentialité
        <select
          name="confidentiality"
          value={form.confidentiality}
          onChange={(e) => setForm({ ...form, confidentiality: e.target.value })}
        >
          {['all', 'management_and_shareholders', 'founders'].map((c) => (
            <option key={c} value={c}>
              {OBJECTIVE_LABELS[c]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Porteur
        <select
          name="owner_id"
          value={form.owner_id}
          onChange={(e) => setForm({ ...form, owner_id: e.target.value })}
        >
          <option value="">Moi</option>
          {view.people.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Déclinaisons (une par ligne, facultatif)
        <textarea
          name="items"
          value={form.items}
          onChange={(e) => setForm({ ...form, items: e.target.value })}
        />
      </label>
      <button type="submit" className="button" data-testid="objective-create-submit">
        Créer
      </button>
    </form>
  )
}
