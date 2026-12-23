import { useId, useRef, useState, type ReactNode } from 'react'

/**
 * Bouton qui ouvre un petit panneau sous lui (menu du compte, « Plus d'actions », choix d'un mois).
 * Le navigateur gère Échap, le clic à côté et le retour du focus (`popover`).
 */
export default function Popover({
  label,
  trigger,
  className = 'button secondary',
  testId,
  children,
}: {
  /** Nom du bouton et du panneau pour un lecteur d'écran, si le texte du bouton ne suffit pas. */
  label?: string
  trigger: ReactNode
  className?: string
  testId: string
  children: (close: () => void) => ReactNode
}) {
  const id = useId()
  const button = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)

  const close = () => panel.current?.hidePopover()
  function put() {
    const box = panel.current
    const from = button.current?.getBoundingClientRect()
    if (!box || !from) return
    const { offsetWidth: width, offsetHeight: height } = box
    // Aligné du côté où il y a de la place, toujours dans l'écran.
    const left = from.left + width > innerWidth - 8 ? from.right - width : from.left
    box.style.left = `${Math.max(8, Math.min(left, innerWidth - width - 8))}px`
    const below = from.bottom + 6
    box.style.top = `${below + height <= innerHeight - 8 ? below : Math.max(8, from.top - height - 6)}px`
  }

  return (
    <>
      <button
        ref={button}
        type="button"
        className={className}
        aria-label={label}
        aria-expanded={open}
        popoverTarget={id}
        data-testid={testId}
      >
        {trigger}
      </button>
      <div
        ref={panel}
        id={id}
        popover="auto"
        className="popover"
        role="group"
        aria-label={label}
        onToggle={(event) => {
          const shown = event.newState === 'open'
          setOpen(shown)
          if (!shown) return removeEventListener('resize', put)
          put()
          addEventListener('resize', put)
        }}
        data-testid={`${testId}-panel`}
      >
        {open && <Content close={close}>{children}</Content>}
      </div>
    </>
  )
}

function Content({
  close,
  children,
}: {
  close: () => void
  children: (close: () => void) => ReactNode
}) {
  return <>{children(close)}</>
}
