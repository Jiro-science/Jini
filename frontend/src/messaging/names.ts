import type { Contact } from './api'
import { formatUntil } from './dates'

export const FORMER = 'Ancien compte'

export const fullName = (person: Contact) => `${person.given_name} ${person.family_name}`

/** « Port-Gentil » : PG ; « Finances » : F. */
export const initials = (name: string) =>
  name
    .split(/[\s-]+/)
    .filter((word) => /^[\p{L}\p{N}]/u.test(word))
    .slice(0, 2)
    .map((word) => word.slice(0, 1).toUpperCase())
    .join('')

/** « Absent, jusqu'au 3 janv. » ; vide si la personne n'a pas de statut en cours. */
export function statusOf(person: Contact | undefined): string | null {
  const status = person?.status
  if (!status || new Date(status.until) <= new Date()) return null
  return `${status.text}, ${formatUntil(status.until)}`
}

// Teintes lisibles sur une bulle dans les deux thèmes ; le vert reste aux miennes.
const NAME_HUES = ['signatures', 'capital', 'finances', 'company', 'directory', 'payslips']

/** Couleur du nom d'une personne : toujours la même. */
export function hueOf(id: string): string {
  let sum = 0
  for (const sign of id) sum = (sum * 31 + sign.charCodeAt(0)) % 9973
  return NAME_HUES[sum % NAME_HUES.length] ?? 'finances'
}
