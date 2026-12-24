import { useEffect, useRef, useState } from 'react'

import { whoIsHere } from '../api'
import { IDENTITY_EVENT, settleIdentity } from '../identity'
import { enterAccount } from '../session'
import { openSignIn } from '../signin'
import Dialog from './Dialog'

/** Action sensible quelque temps après la connexion : confirmer que c'est bien soi, dans une petite
 * fenêtre. L'action reprend ensuite toute seule. */
export default function Reconnect() {
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const ask = (event: Event) => {
      event.preventDefault()
      setOpen(true)
    }
    window.addEventListener(IDENTITY_EVENT, ask)
    return () => {
      window.removeEventListener(IDENTITY_EVENT, ask)
      settleIdentity(false)
    }
  }, [])

  if (!open) return null
  return (
    <Confirm
      onDone={(confirmed) => {
        setOpen(false)
        settleIdentity(confirmed)
      }}
    />
  )
}

function Confirm({ onDone }: { onDone: (confirmed: boolean) => void }) {
  const [away, setAway] = useState(false)
  const before = useRef<ReturnType<typeof whoIsHere>>(null)
  const done = useRef(onDone)
  useEffect(() => {
    done.current = onDone
  })
  useEffect(() => {
    before.current = whoIsHere().catch(() => null)
  }, [])

  // La fenêtre ouverte, on demande au serveur si la connexion est plus récente. Il répond pour la
  // personne vraiment connectée : une autre personne recharge Jini, rien n'est renvoyé à sa place.
  useEffect(() => {
    if (!away) return
    let over = false
    const check = async () => {
      const [first, now] = await Promise.all([before.current, whoIsHere().catch(() => null)])
      if (over || !now) return
      if (!first) before.current = Promise.resolve(now)
      if (!first || now.since === first.since) return
      over = true
      enterAccount(now.user)
      done.current(first.user === now.user)
    }
    const every = window.setInterval(() => void check(), 1500)
    window.addEventListener('focus', check)
    return () => {
      over = true
      window.clearInterval(every)
      window.removeEventListener('focus', check)
    }
  }, [away])

  return (
    <Dialog label="Confirmez que c'est bien vous" onClose={() => onDone(false)} testId="reconnect">
      <div className="form">
        <h2>Confirmez que c'est bien vous</h2>
        <p>Un geste suffit avec votre passkey.</p>
        <p className="discreet" role="status">
          {away
            ? "En attente de la petite fenêtre. L'action reprendra ensuite toute seule."
            : 'Cette action est sensible. Votre saisie est gardée.'}
        </p>
        <button
          type="button"
          className="button"
          onClick={() => setAway(openSignIn())}
          data-testid="reconnect-open"
        >
          {away ? 'Rouvrir la fenêtre' : 'Confirmer'}
        </button>
      </div>
    </Dialog>
  )
}
