import type { SignatureField } from './api'

// Remplis par Jini au moment de la signature (nom, mail, date) : rien à saisir.
export const AUTO_KINDS: string[] = ['full_name', 'email', 'signing_date']

// Une valeur obligatoire manque-t-elle ? (le serveur vérifie de toute façon)
export function missing(fields: SignatureField[], values: Record<string, string>): boolean {
  return fields.some((f) =>
    AUTO_KINDS.includes(f.kind)
      ? false
      : f.kind === 'checkbox'
        ? f.required && values[f.id] !== 'oui'
        : f.required && !values[f.id]?.trim(),
  )
}
