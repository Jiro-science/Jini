import type { ComponentProps } from 'react'

import type { Department, Person } from '../api'
import { functionLabel } from '../labels'
import Avatar from './Avatar'
import { useWidth } from './useWidth'

type Seat = { person: Person; fn: string }
type Branch = { id: string; code: string; name: string; head: Seat[]; members: Seat[] }

// Déjà en haut de l'organigramme : pas répétés dans un pôle.
const TOP = new Set(['president', 'general_manager'])

function name(person: Person): string {
  return `${person.given_name} ${person.family_name}`
}

function holding(people: Person[], fn: string): Seat[] {
  return people
    .filter((p) => p.functions.some((f) => f.function === fn))
    .map((person) => ({ person, fn }))
}

/**
 * Organigramme : le Président en haut, le directeur général en dessous s'il y en a un, puis une
 * branche par pôle (et la finance), du responsable jusqu'à chaque membre. Sur téléphone, les
 * branches descendent les unes sous les autres, comme dès qu'il n'y a plus la place de les mettre côte à
 * côte. Une seule teinte par ligne.
 */
export default function OrgChart({
  people,
  departments,
}: {
  people: Person[]
  departments: Department[]
}) {
  const { ref, width } = useWidth<HTMLDivElement>(900)
  const levels = [holding(people, 'president'), holding(people, 'general_manager')].filter(
    (level) => level.length > 0,
  )
  const active = new Set(departments.filter((d) => d.active).map((d) => d.id))
  // Chacun une seule fois : la finance rattachée à un pôle s'affiche dans son pôle.
  const finance = holding(people, 'finance').filter(
    ({ person }) =>
      !person.functions.some((f) => f.function === 'finance' && active.has(f.department_id ?? '')),
  )
  const branches: Branch[] = departments
    .filter((d) => d.active)
    .map((d) => {
      const seats = people
        .flatMap((person) =>
          person.functions
            .filter((f) => f.department_id === d.id && !TOP.has(f.function))
            .map((f) => ({ person, fn: f.function })),
        )
        .sort((a, b) => name(a.person).localeCompare(name(b.person), 'fr'))
      return {
        id: d.id,
        code: d.code,
        name: d.name,
        head: seats.filter((s) => s.fn === 'department_head'),
        members: seats.filter((s) => s.fn !== 'department_head'),
      }
    })

  // 12,5 rem par branche : en dessous, un nom se couperait.
  const wide = width >= 760 && width >= (branches.length + (finance.length > 0 ? 1 : 0)) * 200
  return (
    <div ref={ref} className={wide ? 'org wide' : 'org tall'} data-testid="org-chart">
      {levels.length === 0 && <p>Aucune fonction de direction en cours.</p>}
      {levels.map((level) => (
        <div key={level[0]?.fn} className="org-level">
          {level.map((seat) => (
            <PersonCard
              key={seat.person.user_id}
              seat={seat}
              large
              tint={seat.fn === 'president' ? 'yellow' : 'blue'}
            />
          ))}
        </div>
      ))}
      <ul className="org-branches">
        {finance.length > 0 && (
          <li>
            <h3>Finance</h3>
            <Seats seats={finance} first />
          </li>
        )}
        {branches.map((b) => (
          <li key={b.id} data-testid="org-department" data-code={b.code}>
            <h3>{b.name}</h3>
            <Seats seats={b.head} first />
            <Seats seats={b.members} />
            {b.head.length + b.members.length === 0 && <p className="org-empty">Personne encore</p>}
          </li>
        ))}
      </ul>
    </div>
  )
}

function Seats({ seats, first = false }: { seats: Seat[]; first?: boolean }) {
  return seats.map((seat, index) => (
    <PersonCard
      key={`${seat.person.user_id}-${seat.fn}`}
      seat={seat}
      tint={index === 0 && first ? 'green' : 'neutral'}
    />
  ))
}

function PersonCard({
  seat,
  tint,
  large = false,
}: {
  seat: Seat
  tint: ComponentProps<typeof Avatar>['tint']
  large?: boolean
}) {
  return (
    <div className={large ? 'org-person large' : 'org-person'}>
      <Avatar person={seat.person} tint={tint} />
      <span>
        <strong>{name(seat.person)}</strong>
        <small>{functionLabel(seat.fn)}</small>
      </span>
    </div>
  )
}
