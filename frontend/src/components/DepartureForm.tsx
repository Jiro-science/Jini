import { useState } from 'react'

import {
  ApiError,
  closeAccount,
  fetchDeparture,
  type DepartureChecklist,
  type Person,
} from '../api'
import { capacityLabel, functionLabel } from '../labels'

// Départ d'un collaborateur (#24), pour le Président : Jini liste ce qu'il faut réattribuer, puis
// clôt le compte (Zitadel et Jini). Une fonction de direction prend d'abord fin par une décision.

export default function DepartureForm({ people }: { people: Person[] }) {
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
      <h2 style={{ margin: 0 }}>Départ d'un collaborateur</h2>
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
          <option value="">—</option>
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
          <p>
            Fonctions de direction (à terminer par une décision) :{' '}
            <strong>{list(checklist.direction_functions, functionLabel)}</strong>
            <br />
            Autres fonctions : {list(checklist.other_functions, functionLabel)}
            <br />
            Qualités : {list(checklist.capacities, capacityLabel)}
            <br />
            Engagements dont la personne est référente : {list(checklist.commitments, (v) => v)}
            <br />
            Biens attribués : {list(checklist.assets ?? [], (v) => v)}
          </p>
          {!checklist.active && <span className="pill">Compte clos</span>}
          {checklist.active && checklist.can_close && (
            <div className="actions">
              <input
                name="rationale"
                placeholder="Pourquoi"
                required
                minLength={3}
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
              />
              <button
                type="button"
                className="button"
                onClick={() => void close()}
                disabled={rationale.trim().length < 3}
                data-testid="departure-close"
              >
                Clore le compte
              </button>
            </div>
          )}
        </div>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  )
}
