import { useEffect, useState, type ReactNode } from 'react'

import { say } from '../toast'
import Dialog from './Dialog'
import Icon from './Icon'
import Popover from './Popover'

type Closing = <A extends unknown[]>(
  action: (...args: A) => Promise<boolean>,
  /** À la place de `done`, quand la fenêtre sert à deux choses. */
  done?: string,
) => (...args: A) => Promise<boolean>
type Form = (closing: Closing) => ReactNode

/**
 * « Nouvelle dépense », « Nouvel objectif »… : un bouton en haut de la page, le formulaire dans
 * une fenêtre. `children` reçoit `closing`, qui entoure l'envoi : réussi, la fenêtre se ferme et
 * `done` le dit ; refusé, elle reste ouverte avec la saisie et le message.
 */
export default function NewItem({
  label,
  testId,
  failure,
  initiallyOpen = false,
  secondary = false,
  done,
  children,
}: {
  label: string
  testId: string
  done?: string
  failure?: string | null
  initiallyOpen?: boolean
  secondary?: boolean
  children: Form
}) {
  const [open, setOpen] = useState(initiallyOpen)
  // L'ancre qui l'a ouvert a servi : recharger la page ou y revenir ne le rouvre pas.
  useEffect(() => {
    if (initiallyOpen && location.hash)
      history.replaceState(history.state, '', location.pathname + location.search)
  }, [initiallyOpen])
  return (
    <>
      <button
        type="button"
        className={secondary ? 'button secondary' : 'button'}
        onClick={() => setOpen(true)}
        data-testid={testId}
      >
        {!secondary && <Icon name="plus" />}
        {label}
      </button>
      {open && (
        <FormWindow label={label} failure={failure} done={done} onClose={() => setOpen(false)}>
          {children}
        </FormWindow>
      )}
    </>
  )
}

/** « Plus d'actions ▾ » : ce qui sert rarement, chacun avec sa fenêtre. */
export function MoreActions({
  items,
  failure,
  testId,
}: {
  items: { label: string; testId: string; form: Form }[]
  failure?: string | null
  testId: string
}) {
  const [open, setOpen] = useState<string | null>(null)
  const chosen = items.find((item) => item.testId === open)
  if (items.length === 0) return null
  return (
    <>
      <Popover
        trigger={
          <>
            Plus d'actions <Icon name="chevron" />
          </>
        }
        testId={testId}
      >
        {(close) => (
          <div className="menu-list">
            {items.map((item) => (
              <button
                key={item.testId}
                type="button"
                onClick={() => {
                  close()
                  setOpen(item.testId)
                }}
                data-testid={item.testId}
              >
                {item.label}
              </button>
            ))}
          </div>
        )}
      </Popover>
      {chosen && (
        <FormWindow label={chosen.label} failure={failure} onClose={() => setOpen(null)}>
          {chosen.form}
        </FormWindow>
      )}
    </>
  )
}

function FormWindow({
  label,
  failure,
  done = "C'est bien enregistré.",
  onClose,
  children,
}: {
  label: string
  failure?: string | null
  done?: string
  onClose: () => void
  children: Form
}) {
  // Une fenêtre rouverte ne montre pas l'erreur d'un essai précédent.
  const [tried, setTried] = useState(false)
  const closing: Closing =
    (action, instead) =>
    async (...args) => {
      setTried(true)
      const ok = await action(...args)
      if (ok) {
        onClose()
        say(instead ?? done)
      }
      return ok
    }
  return (
    <Dialog label={label} onClose={onClose}>
      {tried && failure && (
        <p role="alert" className="notice">
          {failure}
        </p>
      )}
      {children(closing)}
    </Dialog>
  )
}
