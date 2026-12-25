import { useSyncExternalStore } from 'react'

import { savePreferences, type ReadingPreferences } from './api'

// Façon d'écrire et de lire, gardée dans le compte : elle suit la personne sur tous ses appareils
// (porteur, 23/12/2026). Un choix s'applique tout de suite, puis part au serveur.

let current: ReadingPreferences = {
  show_typing: true,
  enter_sends: true,
  density: 'airy',
  opening: 'last_read',
  show_excerpt: true,
  show_time: true,
  folded: [],
}
const listeners = new Set<() => void>()
function set(next: ReadingPreferences) {
  current = next
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export const usePreferences = () => useSyncExternalStore(subscribe, () => current)

// Une relecture partie avant la fin d'un envoi porte les anciens choix.
let sending = 0
let sent = 0
let queue: Promise<unknown> = Promise.resolve()

/** À prendre avant de lire le serveur, puis à rendre avec ce qu'il a répondu. */
export const preferencesMark = () => (sending > 0 ? -1 : sent)

export function receivePreferences(found: ReadingPreferences, mark: number) {
  if (sending === 0 && mark === sent) set(found)
}

/** Échoue si le serveur n'a pas gardé le choix : l'ancien revient. */
export function changePreferences(change: Partial<ReadingPreferences>): Promise<void> {
  const before = current
  set({ ...current, ...change })
  sending += 1
  // Dans l'ordre des clics : le dernier choix est celui qui reste.
  const saving = queue.then(() => savePreferences(change))
  queue = saving.catch(() => undefined)
  return saving
    .then(
      () => undefined,
      (error: unknown) => {
        const undone = Object.fromEntries(
          Object.keys(change).map((key) => [key, before[key as keyof ReadingPreferences]]),
        )
        set({ ...current, ...undone })
        throw error
      },
    )
    .finally(() => {
      sending -= 1
      sent += 1
    })
}

/** Replier une section : si l'envoi échoue, elle se rouvre d'elle-même, sans message. */
export const foldSections = (folded: ReadingPreferences['folded']) =>
  void changePreferences({ folded }).catch(() => undefined)
