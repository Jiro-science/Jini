import type { ReactNode } from 'react'

// Outils d'une longue liste : chercher et trier, puis « Voir plus ». Les listes du capital
// grandiront (actionnaires, phases, mouvements) : la page reste courte, rien n'est caché.

export type Sort<T> = { key: string; label: string; compare: (a: T, b: T) => number }

export function ListTools<T>({
  search,
  onSearch,
  placeholder,
  sorts,
  sort,
  onSort,
  children,
}: {
  search?: string
  onSearch?: (value: string) => void
  placeholder?: string
  sorts: Sort<T>[]
  sort: string
  onSort: (key: string) => void
  children?: ReactNode
}) {
  return (
    <div className="list-tools">
      {onSearch && (
        <input
          type="search"
          placeholder={placeholder}
          aria-label={placeholder}
          value={search}
          onChange={(event) => onSearch(event.target.value)}
        />
      )}
      {children}
      {sorts.length > 1 && (
        <label>
          <span>Trier par</span>
          <select value={sort} onChange={(event) => onSort(event.target.value)}>
            {sorts.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  )
}

export function MoreButton({
  left,
  onMore,
  label = 'Voir plus',
}: {
  left: number
  onMore: () => void
  label?: string
}) {
  if (left <= 0) return null
  return (
    <button type="button" className="button secondary more" onClick={onMore}>
      {label} ({left})
    </button>
  )
}
