import type { Contact } from './api'

export const FORMER = 'Ancien compte'

export const fullName = (person: Contact) => `${person.given_name} ${person.family_name}`
