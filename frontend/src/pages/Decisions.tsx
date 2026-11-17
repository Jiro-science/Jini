import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  confirmDecision,
  fetchCapital,
  fetchDecisions,
  NotSignedInError,
  recordDecision,
  type CapitalMovement,
  type DecisionItem,
} from '../api'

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
    if (error.status === 403) return 'Le Président ou la finance inscrivent une décision.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; decisions: DecisionItem[]; suspended: CapitalMovement[] }
  | { type: 'signed-out' }
  | { type: 'error' }

async function load(signal?: AbortSignal) {
  const [decisions, capital] = await Promise.all([
    fetchDecisions(signal),
    fetchCapital(signal).catch(() => null),
  ])
  const suspended = capital?.movements.filter((m) => m.status === 'suspended') ?? []
  return { decisions, suspended }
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
      <h1>Décisions</h1>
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
                  {!d.effective && ' · en attente de la confirmation du Président'}
                  {d.capital_outcome &&
                    ` · ${d.capital_outcome === 'lift' ? 'lève' : 'annule'} un mouvement suspendu`}
                  <br />
                  <small>{d.summary}</small>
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
            onSubmit={(body) => run(() => recordDecision(body))}
          />
        </>
      )}
    </main>
  )
}

function RecordForm({
  suspended,
  onSubmit,
}: {
  suspended: CapitalMovement[]
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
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
    if (await onSubmit(body)) setForm({ ...form, title: '', summary: '', capital_movement_id: '' })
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
      <button type="submit" className="button">
        Inscrire
      </button>
    </form>
  )
}
