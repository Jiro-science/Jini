import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'

export type MenuEntry = {
  key: string
  label: string
  help?: string
  mark: ReactNode
  /** Un choix parmi d'autres : retenu ou non. */
  checked?: boolean
  disabled?: boolean
  onChoose: () => void
}

/** Bouton qui ouvre un petit menu, au-dessus de tout. Le navigateur gère Échap, le clic à côté et
 * le retour du focus (`popover`). */
export default function Menu({
  label,
  title,
  className,
  entries,
  note,
  testId,
  children,
}: {
  /** Nom pour un lecteur d'écran. */
  label: string
  title: string
  className: string
  entries: MenuEntry[]
  note?: string
  testId: string
  children: ReactNode
}) {
  const id = useId()
  const button = useRef<HTMLButtonElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)

  function put() {
    const box = menu.current
    const from = button.current?.getBoundingClientRect()
    if (!box || !from) return
    const { offsetWidth: width, offsetHeight: height } = box
    const above = from.top - height - 6
    box.style.left = `${Math.max(8, Math.min(from.left, innerWidth - width - 8))}px`
    box.style.top = `${above >= 8 ? above : Math.min(from.bottom + 6, innerHeight - height - 8)}px`
  }

  function move(event: KeyboardEvent) {
    const choices = [...(menu.current?.querySelectorAll<HTMLElement>('button') ?? [])]
    const at = choices.indexOf(document.activeElement as HTMLElement)
    const next = {
      ArrowDown: at + 1,
      ArrowUp: at - 1,
      Home: 0,
      End: -1,
    }[event.key]
    if (next === undefined) return
    event.preventDefault()
    choices.at(next % choices.length)?.focus()
  }

  const first = Math.max(
    0,
    entries.findIndex((entry) => entry.checked),
  )

  return (
    <>
      <button
        ref={button}
        type="button"
        className={className}
        title={title}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        popoverTarget={id}
        data-testid={testId}
      >
        {children}
      </button>
      <div
        ref={menu}
        id={id}
        popover="auto"
        role="menu"
        tabIndex={-1}
        aria-label={title}
        className="choice-menu"
        onKeyDown={move}
        onToggle={(event) => {
          const shown = event.newState === 'open'
          setOpen(shown)
          if (!shown) return removeEventListener('resize', put)
          put()
          // Le clavier d'un téléphone se ferme : la place change.
          addEventListener('resize', put)
        }}
        data-testid={`${testId}-menu`}
      >
        {entries.map((entry, index) => (
          <button
            key={entry.key}
            // Le navigateur y met le focus dès l'ouverture : aucune touche ne se perd. Posé ici, car
            // React ne garde pas cet attribut.
            ref={(element) => {
              element?.toggleAttribute('autofocus', index === first)
            }}
            type="button"
            role={entry.checked === undefined ? 'menuitem' : 'menuitemradio'}
            aria-checked={entry.checked}
            aria-disabled={entry.disabled}
            tabIndex={-1}
            onClick={() => {
              if (entry.disabled) return
              menu.current?.hidePopover()
              entry.onChoose()
            }}
            data-testid={`${testId}-${entry.key}`}
          >
            {entry.mark}
            <span>
              <strong>{entry.label}</strong>
              {entry.help && <small>{entry.help}</small>}
            </span>
          </button>
        ))}
        {note && <p>{note}</p>}
      </div>
    </>
  )
}
