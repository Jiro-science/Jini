import { useState } from 'react'

import Dialog from '../components/Dialog'
import SearchBox from '../components/SearchBox'
import {
  createChannel,
  createGroup,
  createTeam,
  openDirect,
  type Overview,
  type TeamColor,
} from './api'
import ColorChoice from './ColorChoice'
import { failureOf } from './failure'
import { PeopleChoice } from './people'

type Mode = 'people' | 'team' | 'channel'
/** Par où commencer : « Créer une équipe », ou « Nouveau canal » d'une équipe. */
export type Start = { mode: Mode; team?: string }

const TITLES: Record<Mode, string> = {
  people: 'Nouvelle conversation',
  team: 'Créer une équipe',
  channel: 'Nouveau canal',
}

/** Une personne choisie : conversation privée. Plusieurs : groupe, avec ou sans nom. */
export default function NewConversation({
  overview,
  start,
  onClose,
  onOpened,
}: {
  overview: Overview
  start: Start
  onClose: () => void
  onOpened: (id: string) => void
}) {
  const teams = overview.teams.filter((t) => t.can_add_channel)
  const [mode, setMode] = useState<Mode>(start.mode)
  const [chosen, setChosen] = useState<string[]>([])
  const [group, setGroup] = useState(false)
  const [query, setQuery] = useState('')
  const [name, setName] = useState('')
  const [team, setTeam] = useState(start.team ?? teams[0]?.id ?? '')
  const [secret, setSecret] = useState(false)
  const [color, setColor] = useState<TeamColor>('green')
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const asGroup = mode === 'people' && (group || chosen.length > 1)
  const members = teams.find((t) => t.id === team)?.members ?? []
  const candidates = overview.people.filter(
    (p) =>
      p.id !== overview.me &&
      p.member &&
      (mode === 'channel' ? members.includes(p.id) : asGroup || mode === 'team' || p.contact),
  )
  const named = asGroup || mode !== 'people'
  const ready = mode === 'people' ? chosen.length > 0 : name.trim() !== ''

  function create() {
    const only = chosen[0]
    if (mode === 'channel')
      return createChannel(team, { name, private: secret, people: secret ? chosen : [] })
    if (mode === 'team') return createTeam(name, chosen, color)
    return !asGroup && only ? openDirect(only) : createGroup(name, chosen)
  }

  async function submit() {
    setBusy(true)
    setFailure(null)
    try {
      onOpened((await create()).id)
    } catch (error) {
      setFailure(failureOf(error))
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
    <Dialog label={TITLES[mode]} onClose={onClose} testId="new-conversation">
      <div className="form new-conversation">
        <h2>{TITLES[mode]}</h2>
        {start.mode === 'people' && offered.length > 1 && (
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
          <p>
            Une équipe réunit des personnes autour d'un sujet, avec ses canaux. Vous en serez
            propriétaire.
          </p>
        )}
        {mode === 'channel' && !start.team && (
          <label>
            Équipe
            <select
              value={team}
              onChange={(event) => {
                setTeam(event.target.value)
                setChosen([])
              }}
            >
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
        {mode === 'team' && <ColorChoice color={color} onChange={setColor} />}
        {mode === 'channel' && (
          <fieldset className="levels">
            <legend>Qui peut le lire ?</legend>
            <label className="check">
              <input
                type="radio"
                name="channel-access"
                checked={!secret}
                onChange={() => setSecret(false)}
                data-testid="channel-open"
              />
              <span>
                Toute l'équipe
                <small>Canal ouvert</small>
              </span>
            </label>
            <label className="check">
              <input
                type="radio"
                name="channel-access"
                checked={secret}
                onChange={() => setSecret(true)}
                data-testid="channel-private"
              />
              <span>
                Seulement les personnes choisies
                <small>
                  Canal privé. Les propriétaires de l'équipe voient son nom, pas ses messages.
                </small>
              </span>
            </label>
            <p className="discreet">Ce choix ne change plus ensuite.</p>
          </fieldset>
        )}
        {(mode !== 'channel' || secret) && (
          <>
            <SearchBox
              label={mode === 'channel' ? "Chercher dans l'équipe" : 'Chercher une personne'}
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
