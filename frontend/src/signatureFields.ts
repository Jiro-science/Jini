import type { SignatureField } from './api'

// Une valeur obligatoire manque-t-elle ? (le serveur vérifie de toute façon)
export function missing(fields: SignatureField[], values: Record<string, string>): boolean {
  return fields.some((f) =>
    f.kind === 'checkbox'
      ? f.required && values[f.id] !== 'oui'
      : f.required && !values[f.id]?.trim(),
  )
}
