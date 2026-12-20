import { useEffect, useRef, type ReactNode } from 'react'

import Icon from './Icon'

/**
 * Fenêtre (« window ») pour saisir, ou volet (« panel ») pour lire une fiche. Sur téléphone, la
 * fenêtre monte du bas et le volet prend tout l'écran. L'élément `dialog` du navigateur gère le
 * focus, la touche Échap et le blocage de la page derrière.
 */
export default function Dialog({
  label,
  variant = 'window',
  onClose,
  children,
  testId,
}: {
  label: string
  variant?: 'window' | 'panel' | 'viewer' | 'room'
  onClose: () => void
  children: ReactNode
  testId?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    if (dialog && !dialog.open) dialog.showModal()
  }, [])
  return (
    <dialog
      ref={ref}
      className={`dialog ${variant}`}
      aria-label={label}
      data-testid={testId}
      onClose={(event) => event.target === event.currentTarget && onClose()}
    >
      <button
        type="button"
        className="dialog-close"
        aria-label="Fermer"
        onClick={() => ref.current?.close()}
        data-testid="dialog-close"
      >
        <Icon name="close" />
      </button>
      {children}
    </dialog>
  )
}
