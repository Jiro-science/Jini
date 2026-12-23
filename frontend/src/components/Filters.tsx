import { useState, type ReactNode } from 'react'

import type { Choice } from '../filters'
import { matches } from '../matches'
import Icon from './Icon'
import Popover from './Popover'

/** Au-delà, les choix suivants vont derrière un bouton (il peut y avoir beaucoup de pôles). */
const LIMIT = 5

/**
 * Recherche et filtres en pastilles, avec leur nombre, au-dessus d'une liste. `others` : le nom de
 * ce qui déborde (« autres pôles ») ; sans lui, toutes les pastilles restent visibles.
 */
export default function Filters<K extends string>({
  search,
  onSearch,
  placeholder,
  choices,
  value,
  onChoose,
  others,
  label,
  testId,
  children,
}: {
  search?: string
  onSearch?: (value: string) => void
  placeholder?: string
  choices: Choice<K>[]
  value: NoInfer<K>
  onChoose: (key: K) => void
  others?: string
  label: string
  testId: string
  children?: ReactNode
}) {
  const first = others && choices.length > LIMIT + 1 ? choices.slice(0, LIMIT) : choices
  const rest = choices.slice(first.length)
  const hidden = rest.find((c) => c.key === value)
  return (
    <div className="list-filters" data-testid={testId}>
      {onSearch && (
        <input
          type="search"
          placeholder={placeholder}
          aria-label={placeholder}
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          data-testid={`${testId}-search`}
        />
      )}
      {choices.length > 1 && (
        <div className="chips" role="group" aria-label={label}>
          {(hidden ? [...first, hidden] : first).map((choice) => (
            <button
              key={choice.key}
              type="button"
              className="chip"
              aria-pressed={choice.key === value}
              onClick={() => onChoose(choice.key)}
              data-testid={`${testId}-${choice.key}`}
            >
              {choice.label}
              {choice.count !== undefined && <small> {choice.count}</small>}
            </button>
          ))}
          {rest.length > 0 && (
            <Popover
              className="chip"
              trigger={
                <>
                  {rest.length} {others} <Icon name="chevron" />
                </>
              }
              testId={`${testId}-others`}
            >
              {(close) => (
                <Others
                  choices={rest}
                  onChoose={(key) => {
                    close()
                    onChoose(key)
                  }}
                />
              )}
            </Popover>
          )}
        </div>
      )}
      {children}
    </div>
  )
}

function Others<K extends string>({
  choices,
  onChoose,
}: {
  choices: Choice<K>[]
  onChoose: (key: K) => void
}) {
  const [search, setSearch] = useState('')
  const found = choices.filter((c) => matches(c.label, search))
  return (
    <div className="menu-list">
      <input
        type="search"
        placeholder="Chercher"
        aria-label="Chercher"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
      />
      {found.length === 0 && <p>Rien à ce nom.</p>}
      {found.map((choice) => (
        <button key={choice.key} type="button" onClick={() => onChoose(choice.key)}>
          {choice.label}
          {choice.count !== undefined && <small> {choice.count}</small>}
        </button>
      ))}
    </div>
  )
}

/** « Les plus récents ▾ » : l'ordre d'une liste, en lien discret. */
export function SortLink<K extends string>({
  sorts,
  value,
  onSort,
  testId,
}: {
  sorts: readonly { key: K; label: string }[]
  value: K
  onSort: (key: K) => void
  testId: string
}) {
  return (
    <Popover
      className="sort-link"
      trigger={
        <>
          <span className="sr-only">Trier : </span>
          {sorts.find((s) => s.key === value)?.label} <Icon name="chevron" />
        </>
      }
      testId={testId}
    >
      {(close) => (
        <div className="menu-list">
          {sorts.map((sort) => (
            <button
              key={sort.key}
              type="button"
              aria-pressed={sort.key === value}
              onClick={() => {
                close()
                onSort(sort.key)
              }}
              data-testid={`${testId}-${sort.key}`}
            >
              {sort.label}
            </button>
          ))}
        </div>
      )}
    </Popover>
  )
}
