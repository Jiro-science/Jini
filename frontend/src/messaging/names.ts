import type { Contact, Line } from './api'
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

/** Messages non lus, fils suivis compris. */
export const unreadOf = (line: Line) => line.unread + line.threads_unread

/** « Absent, jusqu'au 3 janv. » ; vide si la personne n'a pas de statut en cours. */
export function statusOf(person: Contact | undefined): string | null {
  const status = person?.status
  if (!status || new Date(status.until) <= new Date()) return null
  return `${status.text}, ${formatUntil(status.until)}`
}
