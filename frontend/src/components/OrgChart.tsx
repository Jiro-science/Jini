import { useLayoutEffect, useRef, useState, type ComponentProps } from 'react'

import type { Department, Person } from '../api'
import { functionLabel } from '../labels'
import Avatar from './Avatar'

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

// Jusqu'à trois membres : côte à côte sous leur pôle. Au-delà, une liste sous le pôle : la pyramide
// reste assez étroite pour être lue.
const SIDE_BY_SIDE = 3
// En dessous, plus rien n'est lisible : on fait glisser plutôt que de réduire encore.
const SMALLEST = 0.4

/** Taille réelle de la pyramide et échelle qui la fait tenir entière dans le cadre. */
function useFit(large: boolean) {
  const frame = useRef<HTMLDivElement>(null)
  const tree = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0, fit: 1 })
  useLayoutEffect(() => {
    const outer = frame.current
    const inner = tree.current
    if (!outer || !inner) return
    const measure = () => {
      const { offsetWidth: width, offsetHeight: height } = inner
      if (width === 0 || outer.clientWidth === 0) return
      const fit = Math.max(SMALLEST, Math.min(1, outer.clientWidth / width))
      setSize((old) =>
        old.width === width && old.height === height && old.fit === fit
          ? old
          : { width, height, fit },
      )
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(outer)
    observer.observe(inner)
    return () => observer.disconnect()
  }, [])
  const scale = large ? 1 : size.fit
  // Agrandie, elle s'ouvre sur le sommet, au milieu.
  useLayoutEffect(() => {
    const box = frame.current
    if (box) box.scrollLeft = (box.scrollWidth - box.clientWidth) / 2
  }, [scale, size.width])
  return { frame, tree, scale, ...size }
}

/**
 * Organigramme en pyramide : le Président en haut, le directeur général en dessous s'il y en a un,
 * puis tous les pôles (et la finance) sur une seule ligne, et sous chacun ses membres. Sur un écran
 * étroit, la pyramide se montre entière, en plus petit ; « Agrandir » la rend à sa taille.
 */
export default function OrgChart({
  people,
  departments,
}: {
  people: Person[]
  departments: Department[]
}) {
  const [large, setLarge] = useState(false)
  const { frame, tree, scale, width, height, fit } = useFit(large)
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
  return (
    <div className="org">
      {fit < 0.9 && (
        <button
          type="button"
          className="button secondary org-zoom"
          aria-pressed={large}
          data-testid="org-zoom"
          onClick={() => setLarge(!large)}
        >
          {large ? 'Voir en entier' : 'Agrandir'}
        </button>
      )}
      <div
        ref={frame}
        className="org-frame"
        data-testid="org-chart"
        role="region"
        aria-label="Organigramme"
        tabIndex={0}
      >
        <div
          className="org-size"
          style={
            width > 0
              ? { width: Math.floor(width * scale), height: Math.ceil(height * scale) }
              : undefined
          }
        >
          <div ref={tree} className="org-tree" style={{ transform: `scale(${scale})` }}>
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
            {branches.length > 0 && (
              <ul className="org-branches">
                {branches.map((b) => (
                  <li key={b.id} data-testid="org-department" data-code={b.code}>
                    <h3>{b.name}</h3>
                    {b.head.length > 0 && (
                      <div className="org-heads">
                        {b.head.map((seat) => (
                          <PersonCard key={seat.person.user_id} seat={seat} tint="green" />
                        ))}
                      </div>
                    )}
                    <Members seats={b.members} />
                    {b.head.length + b.members.length === 0 && (
                      <p className="org-empty">Personne encore</p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function Members({ seats }: { seats: Seat[] }) {
  if (seats.length === 0) return null
  return (
    <ul className={seats.length > SIDE_BY_SIDE ? 'org-list' : 'org-branches'}>
      {seats.map((seat) => (
        <li key={`${seat.person.user_id}-${seat.fn}`}>
          <PersonCard seat={seat} tint="neutral" />
        </li>
      ))}
    </ul>
  )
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
