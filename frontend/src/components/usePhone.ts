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
