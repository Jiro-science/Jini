import type { Person } from '../api'

/** La photo choisie par la personne ; sinon ses initiales, à la teinte de sa ligne. */
export default function Avatar({
  person,
  tint = 'neutral',
}: {
  person: Person
  tint?: 'yellow' | 'blue' | 'green' | 'neutral' | 'solid'
}) {
  if (person.photo)
    return (
      <img
        className="portrait"
        src={`/api/directory/${person.user_id}/photo?v=${person.photo}`}
        alt=""
      />
    )
  return (
    <span className={`portrait ${tint}`} aria-hidden>
      {person.given_name.slice(0, 1)}
      {person.family_name.slice(0, 1)}
    </span>
  )
}
