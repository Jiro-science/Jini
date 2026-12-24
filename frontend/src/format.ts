// Mise en forme commune des montants et des dates (français, XAF sans décimale).

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
export function formatXaf(value: string | number): string {
  // Espace insécable ordinaire : la fine (U+202F) manque à la police de Jini.
  return `${XAF.format(Number(value)).replaceAll('\u202f', '\u00a0')}\u00a0XAF`
}

const DAY = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' })

/** Une date en toutes lettres, avec l'année : « 16 décembre 2026 », et « 1er » comme on le dit.
 * Midi : aucun fuseau ne la fait changer de jour. */
/** Le montant d'origine d'une saisie en euros : « 100,55 EUR ». */
export function formatOriginal(amount: string, currency: string): string {
  return `${amount.replace('.', ',')} ${currency}`
}

export function formatDay(value: string): string {
  return DAY.format(new Date(`${value.slice(0, 10)}T12:00:00`)).replace(/^1 /, '1er ')
}

/** « 25000 » écrit « 25 000 » ; ce qui n'est pas un nombre reste tel quel. */
export function groupDigits(text: string): string {
  const found = /^([\d\s]+)([.,]\d*)?$/.exec(text.trim())
  if (!found?.[1]) return text
  const digits = found[1].replace(/\s/g, '')
  return digits.replace(/\B(?=(\d{3})+$)/g, ' ') + (found[2] ?? '')
}

/** Aujourd'hui, à l'heure de l'appareil : « 2026-12-23 ». */
export function isoToday(): string {
  return isoDay(new Date())
}

function isoDay(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export function shiftDay(day: string, by: number): string {
  const date = new Date(`${day}T12:00:00`)
  date.setDate(date.getDate() + by)
  return isoDay(date)
}

/** « 2026-12 » décalé de quelques mois. */
export function monthAfter(month: string, by: number): string {
  const [year = 0, number = 1] = month.split('-').map(Number)
  return new Date(Date.UTC(year, number - 1 + by, 1)).toISOString().slice(0, 7)
}

const CLOCK = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' })

/** Un instant, à l'heure de l'appareil : « 16 décembre 2026 à 14:05 ». */
export function formatMoment(at: string): string {
  const date = new Date(at)
  return `${formatDay(isoDay(date))} à ${CLOCK.format(date)}`
}

const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric', timeZone: 'UTC' })

/** « 2026-12 » écrit « Décembre 2026 ». */
export function formatMonth(period: string): string {
  const text = MONTH.format(new Date(`${period}-01T00:00:00Z`))
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** « décembre », sans l'année : dans une phrase où elle est déjà dite. */
export function monthName(period: string): string {
  return formatMonth(period).replace(/ \d+$/, '').toLowerCase()
}

/** « d'Arnaud », « d'avril », « de Rachelle » : l'élision devant une voyelle ou un h de prénom. */
export function of(name: string): string {
  return /^[aeiouh]/i.test(name.normalize('NFD')) ? `d'${name}` : `de ${name}`
}

/** De la plus récente à la plus ancienne, à la date de la dépense. */
export function latestFirst<T extends { spent_on: string }>(rows: T[]): T[] {
  return rows.toSorted((a, b) => b.spent_on.localeCompare(a.spent_on))
}

const RATE = 655.957
const EUROS = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })

/** Un montant tapé (« 25 000,50 ») en nombre ; null s'il ne se lit pas. */
export function amountOf(text: string): number | null {
  const number = Number(text.replace(/\s/g, '').replace(',', '.'))
  return text.trim() !== '' && Number.isFinite(number) ? number : null
}

/** Actions × prix, au centime exact (sans les écarts des nombres à virgule). */
export function sharesTotal(shares: number, price: number): number {
  return (shares * Math.round(price * 100)) / 100
}

/** L'équivalent au taux fixe, pour repère seulement : le serveur fait le calcul qui compte. */
export function equivalent(amount: string, currency: string): string | null {
  const number = amountOf(amount)
  if (!number) return null
  return currency === 'EUR'
    ? `soit ${formatXaf(number * RATE)} au taux fixe`
    : `soit ${EUROS.format(number / RATE)} au taux fixe`
}
