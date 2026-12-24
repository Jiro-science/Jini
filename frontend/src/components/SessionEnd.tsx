import { useEffect, useRef, useState } from 'react'

import { sessionEnd } from '../api'
import { leaveToSignIn } from '../signin'

const MINUTE = 60_000
/** Prévenir deux minutes avant (ADR-0062). */
const NOTICE = 2 * MINUTE

type Ending = 'soon' | 'day' | 'closed' | null

/** « Votre session va se fermer. » L'heure vient du serveur : un autre onglet a pu la repousser. */
export default function SessionEnd() {
  const [ending, setEnding] = useState<Ending>(null)
  const check = useRef<(awake?: boolean) => void>(() => undefined)

  useEffect(() => {
    let timer = 0
    let left = false
    // Écrire dans un long formulaire, sans rien envoyer, c'est être là : la session continue.
    let touched = 0
    let warned = false
    const touch = () => {
      touched = Date.now()
      if (!warned) return
      warned = false
      void look(true)
    }
    const look = async (awake = false) => {
      window.clearTimeout(timer)
      const end = await sessionEnd(awake).catch(() => undefined)
      if (left) return
      let wait = MINUTE
      if (end === null) setEnding('closed')
      else if (end) {
        const remaining = end.closesAt - Date.now()
        const soon = remaining <= NOTICE
        // Au bout de la journée de travail, plus rien ne prolonge la session.
        const last = end.closesAt >= end.expiresAt
        if (soon && !last && !awake && Date.now() - touched < NOTICE) return void look(true)
        warned = soon && !last
        setEnding(!soon ? null : last ? 'day' : 'soon')
        wait = soon ? Math.max(remaining, 0) + 1500 : remaining - NOTICE + 500
      }
      // Un délai de plus de 24 jours partirait aussitôt.
      if (end !== null)
        timer = window.setTimeout(() => void look(), Math.min(wait, 12 * 60 * MINUTE))
    }
    check.current = (awake) => void look(awake)
    void look()
    // Un ordinateur en veille n'a pas compté les minutes.
    const back = () => document.visibilityState === 'visible' && void look()
    document.addEventListener('visibilitychange', back)
    document.addEventListener('pointerdown', touch)
    document.addEventListener('keydown', touch)
    return () => {
      left = true
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', back)
      document.removeEventListener('pointerdown', touch)
      document.removeEventListener('keydown', touch)
    }
  }, [])

  if (!ending) return null
  return (
    <div className="session-end" role="alert" data-testid="session-end" data-state={ending}>
      <p>
        {ending === 'closed' ? 'Votre session est fermée.' : 'Votre session va se fermer.'}
        {ending === 'day' && ' Enregistrez ce que vous faites, puis reconnectez-vous.'}
      </p>
      {ending === 'soon' ? (
        <button type="button" className="button" onClick={() => check.current(true)}>
          Rester connecté
        </button>
      ) : (
        <button type="button" className="button" onClick={leaveToSignIn}>
          Me reconnecter
        </button>
      )}
    </div>
  )
}
