import type { ReactNode } from 'react'

import { counted } from '../filters'
import { useKeptState } from '../navigation'
import { matches } from '../matches'
import Filters from './Filters'
import { MoreButton } from './ListTools'

const PAGE = 20

/**
 * Une liste avec sa recherche et ses filtres en pastilles, par pages de vingt. `text` : ce que la
 * recherche lit d'une ligne ; `all` : la première pastille (« Tous », « Toutes »).
 */
export default function FilteredList<T>({
  rows,
  text,
  placeholder,
  all,
  kinds,
  others,
  label,
  testId,
  listTestId,
  className = 'records',
  children,
}: {
  rows: readonly T[]
  text: (row: T) => string
  placeholder: string
  all: string
  kinds: readonly { key: string; label: string; keeps: (row: T) => boolean }[]
  others?: string
  /** Nom du groupe de pastilles pour un lecteur d'écran. */
  label: string
  testId: string
  listTestId?: string
  className?: string
  children: (row: T) => ReactNode
}) {
  const [search, setSearch] = useKeptState(`${testId}-search`, '')
  const [only, setOnly] = useKeptState(`${testId}-only`, 'all')
  const [shown, setShown] = useKeptState(`${testId}-shown`, PAGE)
  // Le filtre choisi peut disparaître après un changement : on revient à tout.
  const kind = kinds.find((k) => k.key === only)
  const found = rows.filter((r) => (!kind || kind.keeps(r)) && matches(text(r), search))
  return (
    <>
      <Filters
        search={search}
        onSearch={(value) => {
          setSearch(value)
          setShown(PAGE)
        }}
        placeholder={placeholder}
        choices={counted(rows, all, kinds)}
        value={kind?.key ?? 'all'}
        onChoose={(key) => {
          setOnly(key)
          setShown(PAGE)
        }}
        others={others}
        label={label}
        testId={testId}
      />
      {found.length === 0 && (
        <p role="status" data-testid={`${testId}-none`}>
          Rien ne correspond. Essayez un autre mot ou un autre filtre.
        </p>
      )}
      <ul className={className} data-testid={listTestId}>
        {found.slice(0, shown).map(children)}
      </ul>
      <MoreButton left={found.length - shown} onMore={() => setShown(shown + PAGE)} />
    </>
  )
}
