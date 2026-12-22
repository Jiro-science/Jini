import { useState } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import SearchBox from '../components/SearchBox'
import { createChannel, createGroup, createTeam, openDirect, type Overview } from './api'
import { PeopleChoice } from './people'

type Mode = 'people' | 'team' | 'channel'

/** Une personne choisie : conversation privée. Plusieurs : groupe, avec ou sans nom. */
export default function NewConversation({
  overview,
  onClose,
  onOpened,
}: {
  overview: Overview
  onClose: () => void
  onOpened: (id: string) => void
}) {
  const teams = overview.teams.filter((t) => t.can_add_channel)
  const [mode, setMode] = useState<Mode>('people')
  const [chosen, setChosen] = useState<string[]>([])
  const [group, setGroup] = useState(false)
  const [query, setQuery] = useState('')
  const [name, setName] = useState('')
  const [team, setTeam] = useState(teams[0]?.id ?? '')
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const asGroup = mode === 'people' && (group || chosen.length > 1)
  const candidates = overview.people.filter(
    (p) => p.id !== overview.me && p.member && (asGroup || mode === 'team' || p.contact),
  )
  const named = asGroup || mode !== 'people'
  const ready =
    (mode === 'channel' || chosen.length > 0) && (mode === 'people' || name.trim() !== '')

  async function submit() {
    setBusy(true)
    setFailure(null)
    try {
      const only = chosen[0]
      const { id } =
        mode === 'channel'
          ? await createChannel(team, name)
          : mode === 'team'
            ? await createTeam(name, chosen)
            : !asGroup && only
              ? await openDirect(only)
              : await createGroup(name, chosen)
      onOpened(id)
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.reason
          ? error.reason
          : "Ce n'est pas passé. Réessayez dans un instant.",
      )
      setBusy(false)
    }
  }

  const modes: { id: Mode; label: string; shown: boolean }[] = [
    { id: 'people', label: 'Message', shown: true },
    { id: 'channel', label: 'Canal', shown: teams.length > 0 },
    { id: 'team', label: 'Équipe', shown: overview.can_create_team },
  ]
  const offered = modes.filter((m) => m.shown)

  return (
    <Dialog label="Nouvelle conversation" onClose={onClose} testId="new-conversation">
      <div className="form new-conversation">
        <h2>Nouvelle conversation</h2>
        {offered.length > 1 && (
          <div className="chips">
            {offered.map((m) => (
              <button
                key={m.id}
                type="button"
                className="chip"
                aria-pressed={mode === m.id}
                onClick={() => {
                  setMode(m.id)
                  setChosen([])
                }}
                data-testid={`new-${m.id}`}
              >
                {m.label}
              </button>
            ))}
          </div>
        )}
        {mode === 'team' && (
          <p>Une équipe réunit des personnes de plusieurs pôles, avec ses propres canaux.</p>
        )}
        {mode === 'channel' && (
          <label>
            Équipe
            <select value={team} onChange={(event) => setTeam(event.target.value)}>
              {teams.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {named && (
          <label>
            {mode === 'channel'
              ? 'Nom du canal'
              : mode === 'team'
                ? "Nom de l'équipe"
                : 'Nom du groupe (facultatif)'}
            <input
              maxLength={80}
              value={name}
              onChange={(event) => setName(event.target.value)}
              name="conversation-name"
            />
          </label>
        )}
        {mode !== 'channel' && (
          <>
            <SearchBox
              label="Chercher une personne"
              value={query}
              onChange={setQuery}
              testId="people-search"
            />
            <PeopleChoice people={candidates} chosen={chosen} query={query} onChange={setChosen} />
            {mode === 'people' && overview.can_create_group && chosen.length < 2 && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={group}
                  onChange={(event) => setGroup(event.target.checked)}
                  data-testid="as-group"
                />
                Créer un groupe
              </label>
            )}
          </>
        )}
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <button
          type="button"
          className="button"
          disabled={!ready || busy}
          onClick={() => void submit()}
          data-testid="new-conversation-send"
        >
          {named ? 'Créer' : 'Écrire'}
        </button>
      </div>
    </Dialog>
  )
}
