import { useContext } from 'react'

import { logoUrl, type Contact, type Team } from './api'
import { fullName } from './names'
import { OpenCard } from './profile'
import Avatar from '../components/Avatar'
import { matches } from '../search'

export function Face({ person, online = false }: { person?: Contact; online?: boolean }) {
  return (
    <span className="face">
      {person ? (
        <Avatar person={{ ...person, user_id: person.id, functions: [] }} />
      ) : (
        <span className="portrait neutral" aria-hidden />
      )}
      {online && (
        <span className="online" data-testid="online">
          <span className="sr-only">En ligne</span>
        </span>
      )}
    </span>
  )
}

/** La photo ouvre la carte de profil ; le nom à côté fait de même au clavier. */
export function PersonFace({ person, online }: { person?: Contact; online?: boolean }) {
  const open = useContext(OpenCard)
  if (!person) return <Face />
  return (
    <button
      type="button"
      className="face-button"
      tabIndex={-1}
      aria-hidden
      onClick={() => open(person.id)}
      data-testid="person-face"
    >
      <Face person={person} online={online} />
    </button>
  )
}

export function PersonName({ id, name }: { id: string; name: string }) {
  const open = useContext(OpenCard)
  return (
    <button
      type="button"
      className="person-name"
      title={`Voir la fiche de ${name}`}
      onClick={() => open(id)}
      data-testid="person-name"
    >
      {name}
    </button>
  )
}

/** Logo d'une équipe ; sans image, son initiale sur sa couleur. */
export function TeamLogo({ team }: { team: Team }) {
  if (team.logo) return <img className="team-logo" src={logoUrl(team)} alt="" />
  return (
    <span className="team-logo" data-color={team.color} aria-hidden>
      {team.name.slice(0, 1).toUpperCase()}
    </span>
  )
}

/** Choix de personnes : une recherche, puis des cases. */
export function PeopleChoice({
  people,
  chosen,
  query,
  onChange,
}: {
  people: Contact[]
  chosen: string[]
  query: string
  onChange: (chosen: string[]) => void
}) {
  const shown = people.filter((p) => chosen.includes(p.id) || matches(query, fullName(p)))
  return (
    <ul className="people-choice">
      {shown.length === 0 && <li className="discreet">Personne à ce nom.</li>}
      {shown.map((person) => (
        <li key={person.id}>
          <label className="check">
            <input
              type="checkbox"
              checked={chosen.includes(person.id)}
              onChange={(event) =>
                onChange(
                  event.target.checked
                    ? [...chosen, person.id]
                    : chosen.filter((id) => id !== person.id),
                )
              }
            />
            <Face person={person} />
            <span>{fullName(person)}</span>
          </label>
        </li>
      ))}
    </ul>
  )
}
