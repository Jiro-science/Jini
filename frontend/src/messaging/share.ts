import type { CardKind } from './api'

// Une carte ouvre la fiche dans son propre module : l'identifiant est dans l'ancre, jamais envoyé
// au serveur dans l'adresse.

const PAGES: Record<CardKind, string> = {
  expense: '/expenses',
  document: '/coffre-fort',
  objective: '/objectifs',
}

export const cardPath = (kind: CardKind, id: string) => `${PAGES[kind]}#${id}`

/** Fiche demandée par l'adresse (lien d'une carte), s'il y en a une. */
export function idInAddress(): string | null {
  const id = window.location.hash.slice(1)
  return /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id) ? id : null
}
