import { useEffect, useRef, type ReactNode } from 'react'

import Icon from './Icon'
import { followKeyboard } from './keyboard'
import { focusField } from './usePhone'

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
    if (!dialog) return
    if (!dialog.open) dialog.showModal()
    // Le curseur attend dans le champ principal, pas sur la croix.
    focusField(dialog.querySelector<HTMLElement>('[data-first]'))
    // Une erreur s'affiche en haut : dans un long formulaire, on ne la verrait pas.
    const watch = new MutationObserver((changes) => {
      const added = changes.flatMap((change) => [...change.addedNodes])
      const alert = added.find((node) => node instanceof Element && node.matches('[role=alert]'))
      if (alert) (alert as Element).scrollIntoView({ block: 'center' })
    })
    watch.observe(dialog, { childList: true, subtree: true })
    const unfollow = followKeyboard(dialog)
    return () => {
      watch.disconnect()
      unfollow()
    }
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
