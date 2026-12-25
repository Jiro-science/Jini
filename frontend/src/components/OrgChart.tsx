import type { ComponentProps, CSSProperties } from 'react'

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

// Largeur d'une branche : en dessous, un nom se couperait au milieu d'un mot.
const BRANCH = 148

/** Les pôles rangée par rangée. Sur plusieurs rangées, un nombre pair de colonnes : le tronc
 * descend au milieu, entre deux pôles, et s'ouvre à gauche et à droite. */
function inRows<T>(items: T[], width: number): { rows: T[][]; columns: number } {
  const most = Math.max(2, Math.floor(width / BRANCH))
  if (items.length <= most) return { rows: [items], columns: Math.max(1, items.length) }
  const even = most - (most % 2)
  const perRow = Math.ceil(items.length / Math.ceil(items.length / even))
  const columns = perRow + (perRow % 2)
  const rows: T[][] = []
  for (let at = 0; at < items.length; at += columns) rows.push(items.slice(at, at + columns))
  return { rows, columns }
}

/**
 * Organigramme : le Président en haut, le directeur général en dessous s'il y en a un, puis les
 * pôles (et la finance) qui s'ouvrent à gauche et à droite, chacun du responsable jusqu'à chaque
 * membre. Toujours un arbre : quand la place manque, les pôles passent sur plusieurs rangées.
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
  const poles: Branch[] = departments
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

  const branches =
    finance.length > 0
      ? [{ id: 'finance', code: '', name: 'Finance', head: finance, members: [] }, ...poles]
      : poles
  const { rows, columns } = inRows(branches, width)
  return (
    <div ref={ref} className="org" data-testid="org-chart">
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
      {rows.map((row) => (
        <ul
          key={row[0]?.id}
          className="org-branches"
          style={{ '--colonnes': columns } as CSSProperties}
        >
          {row.map((b) => (
            <li key={b.id} data-testid="org-department" data-code={b.code}>
              <h3>{b.name}</h3>
              <Seats seats={b.head} first />
              <Seats seats={b.members} />
              {b.head.length + b.members.length === 0 && (
                <p className="org-empty">Personne encore</p>
              )}
            </li>
          ))}
        </ul>
      ))}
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
