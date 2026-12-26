import { useSyncExternalStore } from 'react'

// « Votre dépense est bien enregistrée. » : un geste réussi se dit, puis s'efface tout seul.

const SHOWN_FOR = 5_000

export type Notice = { id: number; text: string }

let notice: Notice | null = null
let timer = 0
const listeners = new Set<() => void>()

function change(next: Notice | null) {
  notice = next
  for (const notify of listeners) notify()
}

/** Annonce un geste réussi. Le suivant prend la place du précédent. */
export function say(text: string): void {
  clearTimeout(timer)
  change({ id: (notice?.id ?? 0) + 1, text })
  timer = window.setTimeout(hush, SHOWN_FOR)
}

export function hush(): void {
  clearTimeout(timer)
  change(null)
}

export function useNotice(): Notice | null {
  return useSyncExternalStore(
    (notify) => {
      listeners.add(notify)
      return () => listeners.delete(notify)
    },
    () => notice,
  )
}
