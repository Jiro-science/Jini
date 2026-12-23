// Moments proposés pour « plus tard ». Tout est dans le fuseau de l'appareil ; le serveur reçoit
// l'instant exact.

export type Moment = { key: string; label: string; at: Date }

const pad = (n: number) => String(n).padStart(2, '0')

/** Valeur d'un champ `datetime-local`. */
export const toField = (d: Date) =>
  `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`

/** Le matin : 8 h. Lundi prochain n'est proposé que s'il n'est pas demain. */
export function moments(now: Date): Moment[] {
  const morning = (days: number) =>
    new Date(now.getFullYear(), now.getMonth(), now.getDate() + days, 8, 0)
  const evening = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 18, 0)
  const toMonday = (8 - now.getDay()) % 7 || 7
  return [
    { key: 'hour', label: 'Dans une heure', at: new Date(now.getTime() + 3_600_000) },
    ...(evening.getTime() - now.getTime() > 3_600_000
      ? [{ key: 'evening', label: 'Ce soir', at: evening }]
      : []),
    { key: 'tomorrow', label: 'Demain matin', at: morning(1) },
    ...(toMonday > 1 ? [{ key: 'monday', label: 'Lundi matin', at: morning(toMonday) }] : []),
  ]
}
