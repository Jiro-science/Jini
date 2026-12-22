import { useEffect, useRef, useState } from 'react'

import Icon, { type IconName } from '../components/Icon'
import type { Contact } from './api'
import { fullName, statusOf } from './names'
import { Face } from './people'

type Entry = { id: string; label: string; icon: IconName; count?: number } & (
  { onOpen: () => void; href?: undefined } | { href: string }
)

/** Ma photo, en haut de la colonne : mon statut, et ce qui n'est qu'à moi. */
export default function OwnMenu({ mine, entries }: { mine?: Contact; entries: Entry[] }) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const waiting = entries.reduce((sum, entry) => sum + (entry.count ?? 0), 0)

  useEffect(() => {
    if (!open) return
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  return (
    <div className="own" ref={root}>
      <button
        type="button"
        className="own-button"
        aria-expanded={open}
        aria-controls="own-menu"
        onClick={() => setOpen(!open)}
        data-testid="own-menu"
      >
        <Face person={mine} />
        <span className="conversation-main">
          <strong>{mine ? fullName(mine) : 'Moi'}</strong>
          <span data-testid="own-status">{statusOf(mine) ?? 'Aucun statut'}</span>
        </span>
        {waiting > 0 && <span className="count">{waiting}</span>}
        <Icon name="chevron" />
      </button>
      {open && (
        <ul id="own-menu" className="own-entries">
          {entries.map((entry) => (
            <li key={entry.id}>
              {entry.href !== undefined ? (
                <a href={entry.href} data-testid={`open-${entry.id}`}>
                  <Icon name={entry.icon} />
                  {entry.label}
                </a>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false)
                    entry.onOpen()
                  }}
                  data-testid={`open-${entry.id}`}
                >
                  <Icon name={entry.icon} />
                  {entry.label}
                  {!!entry.count && <span className="count">{entry.count}</span>}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
