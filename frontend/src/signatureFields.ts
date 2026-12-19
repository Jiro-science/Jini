import type { SignatureField } from './api'

const spaces = (text: string) => text.trim().split(/\s+/).join(' ')

/** Le champ a-t-il une valeur acceptable ? (le serveur vérifie de toute façon) */
export function filled(field: SignatureField, values: Record<string, string>): boolean {
  const value = values[field.id]?.trim() ?? ''
  if (field.kind === 'checkbox') return value === 'oui'
  if (field.kind === 'mention') return spaces(value) === spaces(field.expected ?? '')
  return value !== ''
}

export function missing(fields: SignatureField[], values: Record<string, string>): boolean {
  return fields.some((f) => f.required && !filled(f, values))
}
