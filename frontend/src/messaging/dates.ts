const clock = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' })
const day = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' })
const dayWithYear = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long' })
const short = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short' })

export const formatClock = (at: string) => clock.format(new Date(at))

export const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString()

function daysAgo(at: Date): number {
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  return Math.round((start(new Date()) - start(at)) / 86_400_000)
}

export function formatDayTitle(at: string): string {
  const date = new Date(at)
  const ago = daysAgo(date)
  if (ago === 0) return "Aujourd'hui"
  if (ago === 1) return 'Hier'
  const text =
    date.getFullYear() === new Date().getFullYear() ? day.format(date) : dayWithYear.format(date)
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function formatWhen(at: string): string {
  const date = new Date(at)
  const ago = daysAgo(date)
  if (ago === 0) return clock.format(date)
  return ago === 1 ? 'Hier' : short.format(date)
}

export const isToday = (at: string) => daysAgo(new Date(at)) === 0

/** Dans une publication, où les jours se suivent sans titre : « Hier 11:02 ». */
export function formatMoment(at: string): string {
  const when = formatWhen(at)
  return daysAgo(new Date(at)) === 0 ? when : `${when} ${formatClock(at)}`
}

/** « 23 déc. à 18:00 » */
export const formatInstant = (at: string) =>
  `${short.format(new Date(at))} à ${clock.format(new Date(at))}`

/** « jusqu'à 14:30 », « jusqu'au 3 janv. » */
export function formatUntil(at: string): string {
  const date = new Date(at)
  if (daysAgo(date) !== 0) return `jusqu'au ${short.format(date)}`
  // Fin de journée : l'heure exacte n'apprend rien.
  return date.getHours() === 23 ? "jusqu'à ce soir" : `jusqu'à ${clock.format(date)}`
}

const full = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })

export const formatDate = (at: string) => full.format(new Date(at))
