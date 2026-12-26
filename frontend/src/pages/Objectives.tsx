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
import { Choice, FormFoot, Optional, Why } from '../components/Fields'
import FilteredList from '../components/FilteredList'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import Meter from '../components/Meter'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import { idInAddress } from '../messaging/share'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Objectifs (SPEC §6.G) : statut et priorité affichés, pôles concernés, déclinaisons et
// avancement, confidentialité, historique de chaque modification. L'objectif global est vu de
// tous, ses détails par le porteur, la direction et les fondateurs ; le porteur et la direction
// modifient ; pas d'objectifs par pôle pour l'instant (porteur, 18/11/2026). L'abandon exige un
// pourquoi.

const STATUSES = ['to_do', 'in_progress', 'blocked', 'achieved', 'abandoned']
const TONE: Record<string, string> = {
  achieved: 'ok',
  in_progress: 'info',
  blocked: 'ko',
  abandoned: 'ko',
  to_do: 'attente',
}
const PRIORITY_OPTIONS = [
  { value: 'low', label: 'Basse' },
  { value: 'medium', label: 'Moyenne' },
  { value: 'high', label: 'Haute' },
  { value: 'urgent', label: 'Urgente' },
]
const FILTER: Record<string, string> = {
  to_do: 'À faire',
  in_progress: 'En cours',
  blocked: 'Bloqués',
  achieved: 'Atteints',
  abandoned: 'Abandonnés',
}
const PRIORITY_TONE: Record<string, string> = {
  low: '',
  medium: 'info',
  high: 'attente',
  urgent: 'ko',
}
const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'objective_status_refused')
      return 'Statut impossible : abandon motivé ; un objectif atteint ou abandonné est figé.'
    if (error.status === 403) return 'Seuls le porteur et les pôles concernés modifient.'
    if (error.status === 422) return 'Vérifiez les champs : intitulé et pourquoi.'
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
    show(
      () => fetchObjectives(controller.signal),
      (view) => setState({ type: 'ready', view }),
    ).catch((error: unknown) => {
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
            <NewItem
              label="Nouvel objectif"
              testId="objective-new"
              done="L'objectif est créé."
              failure={failure}
            >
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
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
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
              <FilteredList
                rows={state.view.objectives}
                text={(o) => `${o.title} ${o.owner ?? ''} ${o.departments.join(' ')}`}
                placeholder="Chercher un objectif"
                all="Tous"
                kinds={STATUSES.map((status) => ({
                  key: status,
                  label: FILTER[status] ?? status,
                  keeps: (o: ObjectiveView['objectives'][number]) => o.status === status,
                }))}
                label="Filtrer par statut"
                testId="objective-filters"
                listTestId="objectives"
              >
                {(o) => (
                  <RecordRow
                    key={o.id}
                    testId="objective"
                    title={o.title}
                    note={o.owner}
                    date={
                      o.progress !== null && (
                        <>
                          <Meter
                            value={Number(o.progress)}
                            label="Avancement"
                            testId="objective-progress"
                          />
                          <Reached items={o.items} />
                        </>
                      )
                    }
                    status={{
                      label: OBJECTIVE_LABELS[o.status] ?? o.status,
                      tone: TONE[o.status],
                      testId: 'objective-status',
                    }}
                    amount={
                      <span className={`tag ${PRIORITY_TONE[o.priority] ?? ''}`}>
                        {OBJECTIVE_LABELS[o.priority]}
                      </span>
                    }
                    onOpen={() => setOpenId(o.id)}
                  />
                )}
              </FilteredList>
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

/** « 2 étapes sur 3 atteintes » : ce que mesure la barre. */
function Reached({ items }: { items: ObjectiveItem[] }) {
  const counted = items.filter((i) => i.status !== 'abandoned')
  if (counted.length === 0) return null
  const done = counted.filter((i) => i.status === 'achieved').length
  return (
    <small className="reached" data-testid="objective-reached">
      {done} étape{done > 1 ? 's' : ''} sur {counted.length} atteinte{done > 1 ? 's' : ''}
    </small>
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
            <Choice
              legend="Statut"
              name="status"
              value={status}
              onChange={setStatus}
              options={STATUSES.map((s) => ({ value: s, label: OBJECTIVE_LABELS[s] ?? s }))}
            />
            <Choice
              legend="Priorité"
              name="priority"
              value={priority}
              onChange={setPriority}
              options={PRIORITY_OPTIONS}
            />
            <Why
              name="reason"
              label={status === 'abandoned' ? 'Pourquoi' : 'Pourquoi (facultatif)'}
              required={status === 'abandoned'}
              value={reason}
              onChange={setReason}
            />
            <div className="actions">
              <button type="button" className="button secondary" onClick={() => setEditing(false)}>
                Revenir
              </button>
              <button type="submit" className="button" data-testid="objective-status-submit">
                Enregistrer les changements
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
      {o.progress !== null && (
        <div>
          <Meter value={Number(o.progress)} label="Avancement" />
          <Reached items={o.items} />
        </div>
      )}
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
                  {h.item ? `${h.item} : ` : ''}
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
  // Cochée tout de suite ; si le serveur refuse, elle revient et la raison s'affiche.
  const [ticked, setTicked] = useState(false)
  const status = ticked ? 'achieved' : item.status
  const final = status === 'achieved' || status === 'abandoned'
  return (
    <li data-testid="objective-item">
      <span>{item.title}</span>
      <span className={`pill ${TONE[status] ?? ''}`}>{OBJECTIVE_LABELS[status]}</span>
      {editable && !final && (
        <button
          type="button"
          data-testid="objective-item-done"
          onClick={() => {
            setTicked(true)
            void run(() =>
              changeObjectiveItemStatus(item.id, { status: 'achieved', reason: null }),
            ).then(() => setTicked(false))
          }}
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
      <h2>Nouvel objectif</h2>
      <label className="lead-field">
        Objectif
        <input
          name="title"
          required
          minLength={3}
          placeholder="Ex. : ouvrir une station à Port-Gentil"
          value={form.title}
          onChange={(e) => setForm({ ...form, title: e.target.value })}
          data-first
        />
      </label>
      <Why
        label="Pourquoi (impact attendu)"
        placeholder="Ex. : doubler nos courses dans la ville"
        value={form.rationale}
        onChange={(rationale) => setForm({ ...form, rationale })}
      />
      <Choice
        legend="Priorité"
        name="priority"
        value={form.priority}
        onChange={(priority) => setForm({ ...form, priority })}
        options={PRIORITY_OPTIONS}
      />
      <Choice
        legend="Qui peut le voir"
        name="confidentiality"
        cards
        value={form.confidentiality}
        onChange={(confidentiality) => setForm({ ...form, confidentiality })}
        options={['all', 'management_and_shareholders', 'founders'].map((c) => ({
          value: c,
          label: OBJECTIVE_LABELS[c] ?? c,
        }))}
      />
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
      <Optional label="Ajouter des étapes" testId="objective-steps">
        <label>
          Étapes, une par ligne
          <textarea
            name="items"
            value={form.items}
            onChange={(e) => setForm({ ...form, items: e.target.value })}
          />
        </label>
      </Optional>
      <FormFoot
        outcome="Les étapes atteintes font avancer la barre de l'objectif."
        submit="Créer l'objectif"
        testId="objective-create-submit"
      />
    </form>
  )
}
