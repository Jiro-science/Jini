import { useContext, useRef, useState } from 'react'

import { logoUrl, type Contact, type Team } from './api'
import { fullName, initials } from './names'
import { OpenCard } from './profile'
import Avatar from '../components/Avatar'
import Icon from '../components/Icon'
import { focusField } from '../components/usePhone'
import { functionLabel } from '../labels'
import { matches } from '../search'
import { of } from '../format'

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
      title={`Voir la fiche ${of(name)}`}
      onClick={() => open(id)}
      data-testid="person-name"
    >
      {name}
    </button>
  )
}

/** Logo d'une équipe ; sans image, ses initiales sur sa couleur. */
export function TeamLogo({ team }: { team: Team }) {
  if (team.logo) return <img className="team-logo" src={logoUrl(team)} alt="" />
  return (
    <span className="team-logo" data-color={team.color} aria-hidden>
      {initials(team.name)}
    </span>
  )
}

/** Des personnes à choisir : celles qui le sont déjà, un champ pour chercher, puis la liste avec
 * nom et fonction. */
export function PeopleField({
  label,
  people,
  all = people,
  chosen,
  onChange,
  first = false,
}: {
  label: string
  /** Qui peut être ajouté. */
  people: Contact[]
  /** Pour nommer une personne déjà choisie qui n'est plus dans la liste. */
  all?: Contact[]
  chosen: string[]
  onChange: (chosen: string[]) => void
  first?: boolean
}) {
  const [query, setQuery] = useState('')
  const field = useRef<HTMLInputElement>(null)
  const shown = people.filter((p) => !chosen.includes(p.id) && matches(query, fullName(p)))
  const picked = chosen.flatMap((id) => all.find((p) => p.id === id) ?? [])

  function add(person: Contact) {
    onChange([...chosen, person.id])
    setQuery('')
    focusField(field.current)
  }
  function remove(id: string) {
    onChange(chosen.filter((c) => c !== id))
    focusField(field.current)
  }

  return (
    <div className="people-field">
      <div
        className="people-line"
        // Toute la case mène au champ, comme un champ simple.
        onClick={(event) => event.target === event.currentTarget && field.current?.focus()}
      >
        <label htmlFor="people-query">{label}</label>
        {picked.map((person) => (
          <span key={person.id} className="picked" data-testid="person-picked">
            <Face person={person} />
            {person.given_name}
            <button
              type="button"
              aria-label={`Retirer ${fullName(person)}`}
              onClick={() => remove(person.id)}
            >
              <Icon name="close" />
            </button>
          </span>
        ))}
        <input
          ref={field}
          id="people-query"
          type="text"
          autoComplete="off"
          value={query}
          placeholder={chosen.length > 0 ? "Ajouter quelqu'un…" : 'Chercher une personne…'}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            const last = chosen.at(-1)
            if (event.key === 'Backspace' && !query && last) remove(last)
            if (event.key !== 'Enter' || event.nativeEvent.isComposing || !query.trim()) return
            // « Entrée » ajoute la première personne trouvée, sans envoyer le formulaire.
            event.preventDefault()
            if (shown[0]) add(shown[0])
          }}
          data-testid="people-search"
          {...(first && { 'data-first': true })}
        />
      </div>
      {(shown.length > 0 || query.trim() !== '') && (
        <ul>
          {shown.length === 0 && <li className="discreet">Personne à ce nom.</li>}
          {shown.map((person) => (
            <li key={person.id}>
              <button type="button" onClick={() => add(person)} data-testid="person-add">
                <Face person={person} />
                <span>
                  <strong>{fullName(person)}</strong>
                  {person.functions.length > 0 && (
                    <small>{person.functions.map(functionLabel).join(', ')}</small>
                  )}
                </span>
                <span className="add" aria-hidden>
                  Ajouter
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
