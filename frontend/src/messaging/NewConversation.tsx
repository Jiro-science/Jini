import { useEffect, useState, type FormEvent } from 'react'

import { uploadFile } from '../api'
import Dialog from '../components/Dialog'
import { Choice, FormFoot } from '../components/Fields'
import Icon, { type IconName } from '../components/Icon'
import { square } from '../components/square'
import {
  createChannel,
  createGroup,
  createTeam,
  fetchOverview,
  openDirect,
  setTeamLogo,
  type Overview,
  type Rule,
  type TeamColor,
} from './api'
import ColorChoice from './ColorChoice'
import { failureOf } from './failure'
import { initials } from './names'
import { PeopleField } from './people'
import { creatable, type Mode, type Start } from './start'
import { coveredBy, ruleReady } from './rule'
import { RuleField } from './TeamRule'

const MODES: Record<Mode, { label: string; icon: IconName; title: string; help: string }> = {
  people: {
    label: 'Message',
    icon: 'messages',
    title: 'Nouveau message',
    help: 'À une personne, ou à plusieurs pour former un groupe',
  },
  channel: {
    label: 'Canal',
    icon: 'hash',
    title: 'Nouveau canal',
    help: 'Un sujet de discussion dans une équipe',
  },
  team: {
    label: 'Équipe',
    icon: 'people',
    title: 'Nouvelle équipe',
    help: "Des personnes réunies autour d'un sujet, avec ses canaux",
  },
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
  onOpened: (id: string, mode: Mode) => void
}) {
  const teams = overview.teams.filter((t) => t.can_add_channel)
  const [mode, setMode] = useState<Mode>(start.mode)
  const [chosen, setChosen] = useState<string[]>([])
  const [name, setName] = useState('')
  const [team, setTeam] = useState(start.team ?? teams[0]?.id ?? '')
  const [secret, setSecret] = useState(false)
  const [color, setColor] = useState<TeamColor>('green')
  const [logo, setLogo] = useState<File | null>(null)
  const [rule, setRule] = useState<Rule | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const group = mode === 'people' && chosen.length > 1
  const members = teams.find((t) => t.id === team)?.members ?? []
  const others = overview.people.filter((p) => p.id !== overview.me && p.member)
  const covered = coveredBy(mode === 'team' ? rule : null, overview)
  const candidates = others.filter((p) =>
    mode === 'channel'
      ? members.includes(p.id)
      : mode === 'team'
        ? !covered.has(p.id)
        : // À deux, seulement à qui l'on peut écrire ; un groupe réunit plus largement.
          chosen.length === 0
          ? p.contact
          : overview.can_create_group || chosen.includes(p.id),
  )
  const only = chosen.length === 1 ? others.find((p) => p.id === chosen[0]) : undefined
  const blocked = mode === 'people' && only !== undefined && !only.contact
  const ready =
    mode === 'people'
      ? chosen.length > 0 && !blocked
      : name.trim() !== '' && (mode !== 'team' || ruleReady(rule))

  async function create() {
    if (mode === 'channel')
      return createChannel(team, { name, private: secret, people: secret ? chosen : [] })
    if (mode === 'team') {
      const made = await createTeam(name, chosen, color, rule)
      // L'équipe existe déjà : sans son image, elle garde son initiale.
      if (logo) await saveLogo(made.id, logo).catch(() => undefined)
      return made
    }
    return only ? openDirect(only.id) : createGroup(name, chosen)
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!ready || busy) return
    setBusy(true)
    setFailure(null)
    try {
      onOpened((await create()).id, mode)
    } catch (error) {
      setFailure(failureOf(error))
      setBusy(false)
    }
  }

  const { title, help } = MODES[mode]
  const offered = creatable(overview)
  const plural = chosen.length > 1 ? 's' : ''
  const outcome = {
    people: blocked
      ? "Ajoutez quelqu'un d'autre : vous ne pouvez pas lui écrire seul à seul."
      : group
        ? `Un groupe de ${chosen.length + 1} personnes, vous compris.`
        : only
          ? 'Une conversation à deux.'
          : 'Choisissez au moins une personne.',
    channel: 'Ce choix ne pourra plus changer.',
    team: rule
      ? 'Vous en serez propriétaire. Qui entre par la règle lit tout l’historique des canaux ouverts.'
      : chosen.length > 0
        ? `Vous en serez propriétaire, avec ${chosen.length} membre${plural}.`
        : 'Vous en serez propriétaire.',
  }[mode]
  const action = {
    people: only ? `Écrire à ${only.given_name}` : group ? 'Créer le groupe' : 'Écrire',
    channel: 'Créer le canal',
    team: "Créer l'équipe",
  }[mode]

  return (
    <Dialog label={title} onClose={onClose} testId="new-conversation">
      <form className="form new-conversation" onSubmit={(event) => void submit(event)}>
        <h2>{title}</h2>
        <p>{help}</p>
        {offered.length > 1 && (
          <div className="segmented wide" role="radiogroup" aria-label="Que créer ?">
            {offered.map((id) => (
              <label key={id}>
                <input
                  type="radio"
                  name="new-mode"
                  checked={mode === id}
                  onChange={() => {
                    setMode(id)
                    setChosen([])
                    setFailure(null)
                  }}
                  data-testid={`new-${id}`}
                />
                <Icon name={MODES[id].icon} />
                {MODES[id].label}
              </label>
            ))}
          </div>
        )}
        {mode === 'channel' && (
          <>
            <label className="lead-field hash-field">
              Nom du canal
              <input
                required
                maxLength={80}
                value={name}
                onChange={(event) => setName(event.target.value)}
                name="conversation-name"
                autoComplete="off"
                data-first
              />
            </label>
            {teams.length > 1 && (
              <Choice
                legend="Équipe"
                name="channel-team"
                options={teams.map((t) => ({ value: t.id, label: t.name }))}
                value={team}
                onChange={(next) => {
                  setTeam(next)
                  setChosen([])
                }}
                testId="channel-team"
              />
            )}
            <Choice
              legend="Qui peut le lire"
              name="channel-access"
              cards
              options={[
                { value: 'open', label: "Toute l'équipe", help: 'Canal ouvert à ses membres' },
                {
                  value: 'private',
                  label: 'Personnes choisies',
                  help: "Canal privé ; les propriétaires de l'équipe voient son nom, pas ses messages",
                },
              ]}
              value={secret ? 'private' : 'open'}
              onChange={(next) => setSecret(next === 'private')}
              testId="channel-access"
            />
          </>
        )}
        {mode === 'team' && (
          <>
            <div className="team-name">
              <LogoPick name={name} color={color} file={logo} onChange={setLogo} />
              <label className="lead-field">
                Nom de l'équipe
                <input
                  required
                  maxLength={80}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  name="conversation-name"
                  autoComplete="off"
                  data-first
                />
              </label>
            </div>
            {!logo && <ColorChoice color={color} onChange={setColor} />}
            {overview.team_rules.length > 0 && (
              <RuleField
                overview={overview}
                rule={rule}
                onChange={(next) => {
                  const placed = coveredBy(next, overview)
                  setRule(next)
                  setChosen(chosen.filter((id) => !placed.has(id)))
                }}
              />
            )}
          </>
        )}
        {(mode !== 'channel' || secret) && !(mode === 'team' && candidates.length === 0) && (
          <PeopleField
            key={`${mode}:${team}`}
            label={
              mode === 'people'
                ? 'À'
                : mode === 'team'
                  ? rule
                    ? 'En plus de la règle, facultatif'
                    : 'Membres'
                  : 'Personnes'
            }
            people={candidates}
            all={others}
            chosen={chosen}
            onChange={setChosen}
            first={mode === 'people'}
          />
        )}
        {group && (
          <label>
            Nom du groupe, facultatif
            <input
              maxLength={80}
              value={name}
              placeholder="Ex. : Lancement Port-Gentil"
              onChange={(event) => setName(event.target.value)}
              name="conversation-name"
              autoComplete="off"
            />
          </label>
        )}
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <FormFoot
          outcome={outcome}
          submit={action}
          busy={busy}
          disabled={!ready}
          testId="new-conversation-send"
        />
      </form>
    </Dialog>
  )
}

/** La création ne rend que le canal « Général » : son équipe se lit dans la liste. */
async function saveLogo(general: string, file: File) {
  const found = await fetchOverview(true)
  const team = found.conversations.find((c) => c.id === general)?.team_id
  if (team) await setTeamLogo(team, (await uploadFile(file)).id)
}

function LogoPick({
  name,
  color,
  file,
  onChange,
}: {
  name: string
  color: TeamColor
  file: File | null
  onChange: (file: File | null) => void
}) {
  const [preview, setPreview] = useState<string | null>(null)
  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview])
  return (
    <label className="logo-pick" title="Choisir une image">
      {file && preview ? (
        <img className="team-logo" src={preview} alt="" />
      ) : (
        <span className="team-logo" data-color={color} aria-hidden>
          {initials(name) || '?'}
        </span>
      )}
      <span className="logo-camera" aria-hidden>
        <Icon name="camera" />
      </span>
      <input
        type="file"
        className="sr-only"
        accept="image/jpeg,image/png"
        aria-label="Image de l'équipe, facultative"
        onChange={(event) => {
          const picked = event.target.files?.[0]
          event.target.value = ''
          if (!picked) return
          square(picked, 1 / 2).then(
            (image) => {
              setPreview(URL.createObjectURL(image))
              onChange(image)
            },
            () => onChange(null),
          )
        }}
        data-testid="new-team-logo"
      />
    </label>
  )
}
