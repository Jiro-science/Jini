import type { InputHTMLAttributes } from 'react'

import type { FieldKind, SignatureField } from './api'

const spaces = (text: string) => text.trim().split(/\s+/).join(' ')

/** Jini écrit lui-même ces champs : le nom, l'adresse et la date de signature. */
export const AUTOMATIC: readonly FieldKind[] = ['full_name', 'email', 'signing_date']

/** Un signataire extérieur confirme son nom ; tout autre champ automatique ne se touche pas. */
export function isAutomatic(field: SignatureField, values: Record<string, string>): boolean {
  return AUTOMATIC.includes(field.kind) && !(field.id in values)
}

/** Le champ a-t-il une valeur acceptable ? (le serveur vérifie de toute façon) */
export function filled(field: SignatureField, values: Record<string, string>): boolean {
  if (isAutomatic(field, values)) return true
  const value = values[field.id]?.trim() ?? ''
  if (field.kind === 'checkbox') return value === 'oui'
  if (field.kind === 'mention') return spaces(value) === spaces(field.expected ?? '')
  return value !== ''
}

export function missing(fields: SignatureField[], values: Record<string, string>): boolean {
  return fields.some((f) => f.required && !filled(f, values))
}

/** Clavier et contrôle du navigateur selon le champ. */
export function inputFor(kind: FieldKind): InputHTMLAttributes<HTMLInputElement> {
  switch (kind) {
    case 'date':
      return { type: 'date' }
    case 'amount':
      return { inputMode: 'numeric', pattern: '[0-9 ]+', title: 'Un montant sans centimes' }
    case 'number':
      return { inputMode: 'decimal', pattern: '-?[0-9 ]+([.,][0-9]+)?', title: 'Un nombre' }
    case 'phone':
      return { type: 'tel', autoComplete: 'tel' }
    case 'address':
      return { autoComplete: 'street-address' }
    default:
      return { type: 'text' }
  }
}

export function inputHint(field: { kind: FieldKind }): string | null {
  return field.kind === 'amount'
    ? 'En FCFA, sans centimes. Jini ajoute le montant en lettres.'
    : null
}
