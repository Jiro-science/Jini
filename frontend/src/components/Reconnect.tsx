import { useEffect, useState } from 'react'

import { REAUTHENTICATION_EVENT } from '../api'
import Dialog from './Dialog'

/** Action sensible trop longtemps après la connexion : se reconnecter, sans perdre la saisie. */
export default function Reconnect() {
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const show = () => setOpen(true)
    window.addEventListener(REAUTHENTICATION_EVENT, show)
    return () => window.removeEventListener(REAUTHENTICATION_EVENT, show)
  }, [])

  if (!open) return null
  // Application installée sur un téléphone : un nouvel onglet n'aurait pas la même session.
  const installed = window.matchMedia('(display-mode: standalone)').matches
  return (
    <Dialog
      label="Reconnectez-vous pour continuer"
      onClose={() => setOpen(false)}
      testId="reconnect"
    >
      <div className="form">
        <h2>Reconnectez-vous pour continuer</h2>
        <p>
          Cette action est sensible et votre connexion date de plus de quelques minutes. Il faut
          retaper votre mot de passe ou utiliser votre passkey. Rien n'a été enregistré.
        </p>
        <p>
          {installed
            ? "Reconnectez-vous, puis refaites l'action."
            : "Reconnectez-vous dans l'onglet qui s'ouvre, puis revenez ici et recommencez : votre saisie est gardée."}
        </p>
        <a
          className="button"
          href="/api/auth/login"
          target={installed ? undefined : '_blank'}
          rel="noopener"
          onClick={() => setOpen(false)}
        >
          Me reconnecter
        </a>
      </div>
    </Dialog>
  )
}
