import { createContext } from 'react'

/** Ouvre la carte de profil d'une personne, depuis son nom ou sa photo. */
export const OpenCard = createContext<(person: string) => void>(() => undefined)
