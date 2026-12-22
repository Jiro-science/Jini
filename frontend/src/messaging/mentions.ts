// Dans le champ de saisie, une mention s'écrit « @Awa Ndong » ; elle part avec l'identifiant.

export function encodeMentions(text: string, called: ReadonlyMap<string, string>): string {
  let out = text
  // Le nom le plus long d'abord : « Awa Ndong Obame » avant « Awa Ndong ».
  for (const [name, id] of [...called].sort((a, b) => b[0].length - a[0].length))
    out = out.replaceAll(`@${name}`, `@{${id}}`)
  return out
}

export function decodeMentions(
  text: string,
  nameOf: (id: string) => string,
): { text: string; called: Map<string, string> } {
  const called = new Map<string, string>()
  const shown = text.replace(/@\{([0-9a-f-]{36})\}/g, (_, id: string) => {
    called.set(nameOf(id), id)
    return `@${nameOf(id)}`
  })
  return { text: shown, called }
}

/** Un message en une ligne. */
export function summary(
  message: { body: string | null; card: unknown; deleted: boolean },
  nameOf: (id: string) => string,
): string {
  if (message.deleted) return 'Message supprimé'
  return (
    decodeMentions(message.body ?? '', nameOf).text ||
    (message.card ? 'Élément de Jini' : 'Fichier')
  )
}
