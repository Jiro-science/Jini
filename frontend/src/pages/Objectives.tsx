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
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import Meter from '../components/Meter'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import { idInAddress } from '../messaging/share'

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
  const [openId, setOpenId] = useState(idInAddress)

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
      <PageHeader
        title="Objectifs"
        help={<Help section="objectifs" />}
        lead="Où l’on va, et où l’on en est."
        action={
          state.type === 'ready' &&
          state.view.can_create && (
            <NewItem label="Nouvel objectif" testId="objective-new" failure={failure}>
              {(closing) => (
                <CreateForm
                  view={state.view}
                  onSubmit={closing((body: Record<string, unknown>) =>
                    run(() => createObjective(body)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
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
          {state.view.objectives.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="objectives">
                {state.view.objectives.map((o) => (
                  <RecordRow
                    key={o.id}
                    testId="objective"
                    title={o.title}
                    note={o.owner}
                    date={
                      o.progress !== null && (
                        <Meter
                          value={Number(o.progress)}
                          label="Avancement"
                          testId="objective-progress"
                        />
                      )
                    }
                    status={{
                      label: OBJECTIVE_LABELS[o.status] ?? o.status,
                      tone: TONE[o.status],
                      testId: 'objective-status',
                    }}
                    amount={OBJECTIVE_LABELS[o.priority]}
                    onOpen={() => setOpenId(o.id)}
                  />
                ))}
              </ul>
            </div>
          )}
          {state.view.objectives
            .filter((o) => o.id === openId)
            .map((o) => (
              <Objective
                key={o.id}
                objective={o}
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

function Objective({
  objective: o,
  run,
  failure,
  onClose,
}: {
  objective: ObjectiveView['objectives'][number]
  run: (action: () => Promise<unknown>) => Promise<boolean>
  failure: string | null
  onClose: () => void
}) {
  const [editing, setEditing] = useState(false)
  const [status, setStatus] = useState(o.status)
  const [priority, setPriority] = useState(o.priority)
  const [reason, setReason] = useState('')
  const [item, setItem] = useState('')
  const editable = o.can_edit && o.status !== 'achieved' && o.status !== 'abandoned'

  async function save() {
    if (priority !== o.priority && !(await run(() => changeObjectivePriority(o.id, { priority }))))
      return
    if (
      status === o.status ||
      (await run(() => changeObjectiveStatus(o.id, { status, reason: reason || null })))
    )
      setEditing(false)
  }

  return (
    <RecordSheet
      testId="objective-sheet"
      share={{ kind: 'objective', id: o.id }}
      title={o.title}
      status={{ label: OBJECTIVE_LABELS[o.status] ?? o.status, tone: TONE[o.status] }}
      failure={failure}
      onClose={onClose}
      facts={[
        ['Pourquoi', o.details && o.rationale],
        ['Porteur', o.owner],
        ['Priorité', OBJECTIVE_LABELS[o.priority]],
        ['Pôles', o.departments.join(', ')],
        ['Visible par', OBJECTIVE_LABELS[o.confidentiality]],
      ]}
      actions={
        editable &&
        (editing ? (
          <form
            className="form"
            onSubmit={(event) => {
              event.preventDefault()
              void save()
            }}
          >
            <label>
              Statut
              <select name="status" value={status} onChange={(e) => setStatus(e.target.value)}>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {OBJECTIVE_LABELS[s]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Priorité
              <select
                name="priority"
                value={priority}
                onChange={(e) => setPriority(e.target.value)}
              >
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {OBJECTIVE_LABELS[p]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {status === 'abandoned' ? 'Pourquoi' : 'Pourquoi (facultatif)'}
              <input
                name="reason"
                required={status === 'abandoned'}
                minLength={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </label>
            <div className="actions">
              <button type="button" className="button secondary" onClick={() => setEditing(false)}>
                Revenir
              </button>
              <button type="submit" className="button" data-testid="objective-status-submit">
                Enregistrer
              </button>
            </div>
          </form>
        ) : (
          <button
            type="button"
            className="button"
            data-testid="objective-edit"
            onClick={() => setEditing(true)}
          >
            Mettre à jour
          </button>
        ))
      }
    >
      {o.progress !== null && <Meter value={Number(o.progress)} label="Avancement" />}
      {(o.items.length > 0 || editable) && <h3>Étapes</h3>}
      <ul className="steps">
        {o.items.map((i) => (
          <Item key={i.id} item={i} editable={editable} run={run} />
        ))}
      </ul>
      {editable && (
        <form
          className="inline-add"
          onSubmit={(event) => {
            event.preventDefault()
            void run(() => addObjectiveItem(o.id, { title: item })).then((ok) => ok && setItem(''))
          }}
        >
          <input
            name="item"
            aria-label="Nouvelle étape"
            placeholder="Ajouter une étape"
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
      {o.history.length > 0 && (
        <details>
          <summary>Historique ({o.history.length})</summary>
          <ul className="history">
            {o.history.map((h, index) => (
              <li key={index}>
                <strong>
                  {h.item ? `${h.item} : ` : ''}
                  {OBJECTIVE_LABELS[h.value] ?? h.value}
                </strong>
                <small>
                  {h.actor}, {DATE.format(new Date(h.occurred_at))}
                  {h.reason ? `. ${h.reason}` : ''}
                </small>
              </li>
            ))}
          </ul>
        </details>
      )}
    </RecordSheet>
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
      <span>{item.title}</span>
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
