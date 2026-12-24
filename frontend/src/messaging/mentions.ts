import type { Call } from './api'
import { withoutMarks } from './markup'

// Dans le champ de saisie, une mention s'écrit « @Awa Ndong » ou « @canal » ; elle part avec
// l'identifiant de la personne, ou le mot du serveur.

export const CALLS: Record<Call, string> = { all: 'tous', channel: 'canal', team: 'équipe' }
export const CALL_HELP: Record<Call, string> = {
  all: 'Prévenir tout le groupe',
  channel: 'Prévenir tous ceux qui lisent ce canal',
  team: "Prévenir toute l'équipe",
}

const label = (id: string, nameOf: (id: string) => string) =>
  id in CALLS ? CALLS[id as Call] : nameOf(id)

/** `calls` : mentions de tous permises ici ; écrites en toutes lettres, elles comptent aussi. */
export function encodeMentions(
  text: string,
  called: ReadonlyMap<string, string>,
  calls: readonly Call[] = [],
): string {
  const known = new Map([...calls.map((c): [string, string] => [CALLS[c], c]), ...called])
  let out = text
  // Le nom le plus long d'abord : « Awa Ndong Obame » avant « Awa Ndong ».
  for (const [name, id] of [...known].sort((a, b) => b[0].length - a[0].length))
    out =
      id in CALLS
        ? // « @canalisation » n'appelle personne.
          out.replace(new RegExp(`(?<![\\p{L}\\p{N}])@${name}(?![\\p{L}\\p{N}])`, 'gu'), `@{${id}}`)
        : out.replaceAll(`@${name}`, `@{${id}}`)
  return out
}

export function decodeMentions(
  text: string,
  nameOf: (id: string) => string,
): { text: string; called: Map<string, string> } {
  const called = new Map<string, string>()
  const shown = text.replace(/@\{([0-9a-f-]{36}|all|channel|team)\}/g, (_, id: string) => {
    called.set(label(id, nameOf), id)
    return `@${label(id, nameOf)}`
  })
  return { text: shown, called }
}

/** Un extrait tel qu'on le lit : les noms, sans les marques de mise en forme. */
export const excerptOf = (text: string, nameOf: (id: string) => string) =>
  withoutMarks(decodeMentions(text, nameOf).text)

/** Un message en une ligne. */
export function summary(
  message: { title: string | null; body: string | null; card: unknown; deleted: boolean },
  nameOf: (id: string) => string,
): string {
  if (message.deleted) return 'Message supprimé'
  const text = excerptOf(message.body ?? '', nameOf)
  const shown = text || (message.card ? 'Élément de Jini' : 'Fichier')
  return message.title ? `${message.title} : ${shown}` : shown
}
