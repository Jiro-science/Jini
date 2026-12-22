import type { Contact } from './api'
import { fullName } from './names'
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
