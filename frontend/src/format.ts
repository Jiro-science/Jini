// Mise en forme commune des montants et des dates (français, XAF sans décimale).

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const DAY = new Intl.DateTimeFormat('fr-FR', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
})

export function formatXaf(value: string | number): string {
  // Espace insécable ordinaire : la fine (U+202F) manque à la police de Jini.
  return `${XAF.format(Number(value)).replaceAll('\u202f', '\u00a0')}\u00a0XAF`
}

/** Date du calendrier (« 2026-12-16 ») écrite « 16 déc. 2026 », sans décalage de fuseau. */
export function formatDay(value: string): string {
  return DAY.format(new Date(`${value}T00:00:00Z`))
}

const LONG_DAY = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'long' })
const LONG_DATE = new Intl.DateTimeFormat('fr-FR', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
})

/** « 16 décembre », avec l'année si ce n'est pas celle en cours, et « 1er » comme on le dit. */
export function formatLongDay(day: string, today = new Date()): string {
  const date = new Date(`${day.slice(0, 10)}T12:00:00`)
  const format = date.getFullYear() === today.getFullYear() ? LONG_DAY : LONG_DATE
  return format.format(date).replace(/^1 /, '1er ')
}

const CLOCK = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' })

/** Un instant, à l'heure de l'appareil : « 16 décembre à 14:05 ». */
export function formatMoment(at: string): string {
  const date = new Date(at)
  const pad = (n: number) => String(n).padStart(2, '0')
  const day = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  return `${formatLongDay(day)} à ${CLOCK.format(date)}`
}

const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric', timeZone: 'UTC' })

/** « 2026-12 » écrit « Décembre 2026 ». */
export function formatMonth(period: string): string {
  const text = MONTH.format(new Date(`${period}-01T00:00:00Z`))
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** De la plus récente à la plus ancienne, à la date de la dépense. */
export function latestFirst<T extends { spent_on: string }>(rows: T[]): T[] {
  return rows.toSorted((a, b) => b.spent_on.localeCompare(a.spent_on))
}
