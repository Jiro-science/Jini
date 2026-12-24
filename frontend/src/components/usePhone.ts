import { useSyncExternalStore } from 'react'

const PHONE = '(max-width: 47.99rem)'

/** Écran de téléphone : même limite que les feuilles de style. */
export function usePhone(): boolean {
  return useSyncExternalStore(
    (notify) => {
      const query = window.matchMedia(PHONE)
      query.addEventListener('change', notify)
      return () => query.removeEventListener('change', notify)
    },
    () => window.matchMedia(PHONE).matches,
  )
}

/** Mettre le curseur dans un champ, sauf au téléphone : le clavier ne s'ouvre jamais tout seul. */
export function focusField(field: HTMLElement | null | undefined): void {
  if (!window.matchMedia(PHONE).matches) field?.focus({ preventScroll: true })
}
