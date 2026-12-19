// Ce qui complète une décision (forme, motifs, participants, lien) et le corps envoyé.

export type Details = {
  form: string
  grounds: string
  participants: string[]
  others: string
  // « type:identifiant » de ce à quoi la décision se rattache.
  link: string
}

export const NO_DETAILS: Details = { form: '', grounds: '', participants: [], others: '', link: '' }

/** Le corps attendu par le serveur ; rien n'est envoyé de ce qui n'est pas rempli. */
export function detailsBody(d: Details): Record<string, unknown> {
  const [target_type, target_id] = d.link.split(':')
  return {
    ...(d.form ? { form: d.form } : {}),
    ...(d.grounds.trim() ? { grounds: d.grounds.trim() } : {}),
    participants: [
      ...d.participants.map((user_id) => ({ user_id })),
      ...d.others
        .split(',')
        .map((name) => name.trim())
        .filter(Boolean)
        .map((name) => ({ name })),
    ],
    links: target_id ? [{ target_type, target_id }] : [],
  }
}
