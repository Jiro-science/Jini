import { useState, type ReactNode } from 'react'

import Dialog from './Dialog'
import Icon from './Icon'

type Closing = <A extends unknown[]>(
  action: (...args: A) => Promise<boolean>,
) => (...args: A) => Promise<boolean>

/**
 * « Nouvelle dépense », « Nouvel objectif »… : un bouton en haut de la page, le formulaire dans
 * une fenêtre. `children` reçoit `closing`, qui entoure l'envoi : réussi, la fenêtre se ferme ;
 * refusé, elle reste ouverte avec la saisie et le message.
 */
export default function NewItem({
  label,
  testId,
  failure,
  initiallyOpen = false,
  secondary = false,
  children,
}: {
  label: string
  testId: string
  failure?: string | null
  initiallyOpen?: boolean
  secondary?: boolean
  children: (closing: Closing) => ReactNode
}) {
  const [open, setOpen] = useState(initiallyOpen)
  // Une fenêtre rouverte ne montre pas l'erreur d'un essai précédent.
  const [tried, setTried] = useState(false)
  const closing: Closing =
    (action) =>
    async (...args) => {
      setTried(true)
      const ok = await action(...args)
      if (ok) setOpen(false)
      return ok
    }
  return (
    <>
      <button
        type="button"
        className={secondary ? 'button secondary' : 'button'}
        onClick={() => {
          setTried(false)
          setOpen(true)
        }}
        data-testid={testId}
      >
        {!secondary && <Icon name="plus" />}
        {label}
      </button>
      {open && (
        <Dialog label={label} onClose={() => setOpen(false)}>
          {tried && failure && (
            <p role="alert" className="notice">
              {failure}
            </p>
          )}
          {children(closing)}
        </Dialog>
      )}
    </>
  )
}
