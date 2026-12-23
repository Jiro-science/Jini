import { useState } from 'react'

import Icon from '../components/Icon'
import SearchBox from '../components/SearchBox'
import { matches } from '../search'
import type { Contact, Line, Overview, Team } from './api'
import ChannelMenu from './ChannelMenu'
import { unreadOf } from './names'
import { PersonFace, TeamLogo } from './people'
import { Unread } from './Talks'

const plural = (count: number, one: string, many = `${one}s`) =>
  `${count} ${count > 1 ? many : one}`

function about(team: Team, channels: number, people: ReadonlyMap<string, Contact>): string {
  const members = plural(team.members.length, 'membre')
  if (team.kind !== 'shared')
    return [
      team.kind === 'department' && 'Équipe du pôle',
      members,
      plural(channels, 'canal', 'canaux'),
    ]
      .filter(Boolean)
      .join(' · ')
  const owners = team.owners.flatMap((id) => people.get(id)?.given_name ?? [])
  return [
    owners.length > 0 &&
      `${owners.length > 1 ? 'Propriétaires' : 'Propriétaire'} : ${owners.join(', ')}`,
    members,
  ]
    .filter(Boolean)
    .join(' · ')
}

/** Mes équipes, en tuiles. */
export function TeamGrid({
  overview,
  people,
  onTeam,
  onNew,
}: {
  overview: Overview
  people: ReadonlyMap<string, Contact>
  onTeam: (team: string) => void
  onNew: () => void
}) {
  const [query, setQuery] = useState('')
  const [closed, setClosed] = useState(false)
  const anyClosed = overview.teams.some((t) => t.closed)
  const channelsOf = (team: Team) => overview.conversations.filter((c) => c.team_id === team.id)
  const shown = overview.teams.filter(
    (t) =>
      t.closed === (closed && anyClosed) &&
      (matches(query, t.name) || channelsOf(t).some((c) => matches(query, c.name))),
  )

  return (
    <div className="teams">
      <div className="teams-tools">
        <SearchBox
          label="Chercher une équipe ou un canal"
          value={query}
          onChange={setQuery}
          testId="team-search"
        />
        {anyClosed && (
          <div className="filters" role="group" aria-label="Filtrer">
            <button
              type="button"
              className="chip"
              aria-pressed={!closed}
              onClick={() => setClosed(false)}
              data-testid="teams-open"
            >
              Mes équipes
            </button>
            <button
              type="button"
              className="chip"
              aria-pressed={closed}
              onClick={() => setClosed(true)}
              data-testid="teams-closed"
            >
              Équipes fermées
            </button>
          </div>
        )}
      </div>
      <ul className="team-grid">
        {shown.map((team) => {
          const channels = channelsOf(team)
          const unread = channels.filter((c) => !c.hidden).reduce((sum, c) => sum + unreadOf(c), 0)
          return (
            <li key={team.id}>
              <button
                type="button"
                className="team-tile"
                onClick={() => onTeam(team.id)}
                data-testid="team"
              >
                <TeamLogo team={team} />
                <strong>{team.name}</strong>
                <span>{about(team, channels.length, people)}</span>
                {unread > 0 && (
                  <span className="count">
                    {unread} {unread > 1 ? 'non lus' : 'non lu'}
                  </span>
                )}
              </button>
            </li>
          )
        })}
        {overview.can_create_team && !closed && (
          <li>
            <button type="button" className="team-tile new" onClick={onNew} data-testid="new-team">
              <Icon name="plus" />
              <strong>Créer une équipe</strong>
            </button>
          </li>
        )}
      </ul>
      {shown.length === 0 && <p className="discreet">Aucune équipe.</p>}
    </div>
  )
}

/** Une équipe ouverte : ses canaux et ses membres. */
export function TeamChannels({
  team,
  overview,
  people,
  online,
  chosen,
  onChoose,
  onBack,
  onSettings,
  onNew,
  onChanged,
}: {
  team: Team
  overview: Overview
  people: ReadonlyMap<string, Contact>
  online: ReadonlySet<string>
  chosen: string | null
  onChoose: (id: string) => void
  onBack: () => void
  onSettings: () => void
  onNew: () => void
  onChanged: () => Promise<unknown>
}) {
  const [showHidden, setShowHidden] = useState(false)
  const [menu, setMenu] = useState<string | null>(null)
  const channels = overview.conversations
    .filter((c) => c.team_id === team.id)
    .sort((a, b) => Number(b.general) - Number(a.general) || a.name.localeCompare(b.name, 'fr'))
  const hidden = channels.filter((c) => c.hidden)
  const opened = channels.find((c) => c.id === menu)

  const row = (line: Line) => (
    <li key={line.id} className="channel-row" data-testid="channel-row">
      <button
        type="button"
        className="channel"
        aria-current={line.id === chosen ? 'true' : undefined}
        onClick={() => onChoose(line.id)}
        data-testid="channel"
      >
        <Icon name={line.private ? 'lock' : 'hash'} />
        <span className={unreadOf(line) > 0 ? 'channel-name waiting' : 'channel-name'}>
          {line.name}
        </span>
        {line.private && <small>privé</small>}
        {line.closed && !team.closed && <small>fermé</small>}
        {line.notify === 'none' && <Icon name="muted" />}
        <Unread line={line} />
      </button>
      <button
        type="button"
        className="icon-button"
        aria-label={`Réglages du canal ${line.name}`}
        onClick={() => setMenu(line.id)}
        data-testid="open-channel-menu"
      >
        <Icon name="more" />
      </button>
    </li>
  )

  return (
    <div className="team-open" data-testid="team-open">
      <header className="team-head">
        <TeamLogo team={team} />
        <div>
          <h2>{team.name}</h2>
          <button type="button" className="team-back" onClick={onBack} data-testid="team-back">
            <Icon name="chevron" />
            Toutes les équipes
          </button>
        </div>
        <button
          type="button"
          className="icon-button"
          aria-label="Réglages et membres de l'équipe"
          onClick={onSettings}
          data-testid="open-team-settings"
        >
          <Icon name="settings" />
        </button>
      </header>
      <div className="conversations-list">
        {team.closed && <p className="discreet">Équipe fermée : elle se lit seulement.</p>}
        <h2>Canaux</h2>
        <ul>{channels.filter((c) => !c.hidden).map(row)}</ul>
        {hidden.length > 0 && (
          <>
            <button
              type="button"
              className="channel quiet"
              aria-expanded={showHidden}
              onClick={() => setShowHidden(!showHidden)}
              data-testid="hidden-channels"
            >
              <Icon name="hidden" />
              {plural(hidden.length, 'canal masqué', 'canaux masqués')}
            </button>
            {showHidden && <ul>{hidden.map(row)}</ul>}
          </>
        )}
        {team.can_add_channel && (
          <button type="button" className="channel new" onClick={onNew} data-testid="new-channel">
            <Icon name="plus" />
            Nouveau canal
          </button>
        )}
        <h2>Membres · {team.members.length}</h2>
        <div className="face-pile">
          {team.members.slice(0, 12).map((id) => (
            <PersonFace key={id} person={people.get(id)} online={online.has(id)} />
          ))}
        </div>
      </div>
      {opened && <ChannelMenu line={opened} onClose={() => setMenu(null)} onChanged={onChanged} />}
    </div>
  )
}
