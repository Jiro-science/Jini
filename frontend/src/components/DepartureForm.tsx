import { useState } from 'react'

import {
  ApiError,
  closeAccount,
  fetchDeparture,
  type DepartureChecklist,
  type Person,
} from '../api'
import { capacityLabel, functionLabel } from '../labels'
import { FormFoot, Why } from './Fields'

// Départ d'un collaborateur (#24), pour le Président : Jini liste ce qu'il faut réattribuer, puis
// clôt le compte (Zitadel et Jini). Une fonction de direction prend d'abord fin par une décision.

export default function DepartureForm({
  people,
  onDone,
}: {
  people: Person[]
  /** Compte clos : la page derrière se relit. */
  onDone: () => void
}) {
  const [userId, setUserId] = useState('')
  const [checklist, setChecklist] = useState<DepartureChecklist | null>(null)
  const [rationale, setRationale] = useState('')
  const [message, setMessage] = useState<string | null>(null)

  async function prepare() {
    setMessage(null)
    try {
      setChecklist(await fetchDeparture(userId))
    } catch {
      setMessage('Liste indisponible. Réessayez dans un instant.')
    }
  }

  async function close() {
    setMessage(null)
    try {
      await closeAccount(userId, rationale)
      setChecklist(await fetchDeparture(userId))
      setMessage('Compte clos.')
      onDone()
    } catch (error) {
      setMessage(
        error instanceof ApiError && error.code === 'functions_to_end'
          ? "Mettez d'abord fin aux fonctions de direction par une décision."
          : 'Clôture impossible (connexion récente exigée).',
      )
    }
  }

  const list = (items: { label: string }[], label: (value: string) => string) =>
    items.length === 0 ? 'aucune' : items.map((i) => label(i.label)).join(', ')

  return (
    <section className="form" data-testid="departure">
      <h2>Départ d'un collaborateur</h2>
      <label>
        Personne
        <select
          name="person"
          value={userId}
          onChange={(e) => {
            setUserId(e.target.value)
            setChecklist(null)
          }}
        >
          <option value="">Choisir…</option>
          {people.map((p) => (
            <option key={p.user_id} value={p.user_id}>
              {p.given_name} {p.family_name}
            </option>
          ))}
        </select>
      </label>
      {userId && !checklist && (
        <button
          type="button"
          className="button secondary"
          onClick={() => void prepare()}
          data-testid="departure-prepare"
        >
          Voir ce qu'il faut réattribuer
        </button>
      )}
      {checklist && (
        <div data-testid="departure-checklist">
          <dl className="facts-list">
            <dt>Fonctions de direction, à terminer par une décision</dt>
            <dd>
              <strong>{list(checklist.direction_functions, functionLabel)}</strong>
            </dd>
            <dt>Autres fonctions</dt>
            <dd>{list(checklist.other_functions, functionLabel)}</dd>
            <dt>Qualités</dt>
            <dd>{list(checklist.capacities, capacityLabel)}</dd>
            <dt>Engagements dont la personne est référente</dt>
            <dd>{list(checklist.commitments, (v) => v)}</dd>
            <dt>Biens attribués</dt>
            <dd>{list(checklist.assets ?? [], (v) => v)}</dd>
          </dl>
          {!checklist.active && <span className="pill">Compte clos</span>}
          {checklist.active && checklist.can_close && (
            <form
              className="form"
              onSubmit={(event) => {
                event.preventDefault()
                void close()
              }}
            >
              <Why value={rationale} onChange={setRationale} />
              <FormFoot
                outcome="La personne ne pourra plus se connecter ; ce qu'elle a fait reste."
                submit="Clore le compte"
                missing={rationale.trim().length < 3 && 'Dites pourquoi, en quelques mots.'}
                testId="departure-close"
              />
            </form>
          )}
        </div>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  )
}
