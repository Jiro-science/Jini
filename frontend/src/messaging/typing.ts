import { useCallback, useState } from 'react'

import { useLive } from './live'

// « Est en train d'écrire », à deux ou en groupe : le serveur n'annonce rien pour un canal. Rien
// n'est enregistré ; sans nouvelle frappe, l'indication s'efface d'elle-même.

const SHOWN = 6000

type Typing = { conversation: string; person: string; at: number }

/** Qui écrit en ce moment, conversation par conversation. */
export function useTyping(enabled: boolean, me: string | undefined): (id: string) => string[] {
  const [typing, setTyping] = useState<readonly Typing[]>([])

  useLive(enabled, (event) => {
    const { conversation, by } = event
    if (!conversation || !by || by === me) return
    const others = (before: readonly Typing[]) =>
      before.filter((t) => t.conversation !== conversation || t.person !== by)
    if (event.kind === 'message')
      // Rien à retirer : même liste, donc aucun nouvel affichage.
      setTyping((before) => (others(before).length === before.length ? before : others(before)))
    else if (event.kind === 'typing') {
      const at = Date.now()
      setTyping((before) => [...others(before), { conversation, person: by, at }])
      window.setTimeout(
        () =>
          setTyping((before) =>
            before.filter((t) => t.conversation !== conversation || t.person !== by || t.at !== at),
          ),
        SHOWN,
      )
    }
  })

  return useCallback(
    (id: string) => typing.filter((t) => t.conversation === id).map((t) => t.person),
    [typing],
  )
}
