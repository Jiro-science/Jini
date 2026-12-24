import { monthAfter } from './format'

/** Création de TaxiPay : ni paie ni bien avant (ADR-0057, `jini/dates.py`). */
export const COMPANY_START = '2025-01-01'

// Des montants regroupés par mois ou par jour, pour les graphiques et leurs chiffres clés.

/** `period` : un mois (« 2026-12 ») ou un jour (« 2026-12-23 »). */
export type Amount = { period: string; type: string; amount: number }

/** Nombre de jours d'un mois. */
export const daysIn = (month: string) => {
  const [year = 0, number = 1] = month.split('-').map(Number)
  return new Date(Date.UTC(year, number, 0)).getUTCDate()
}

export const totalOf = (rows: Amount[], month: string) =>
  rows.filter((r) => r.period.startsWith(month)).reduce((sum, r) => sum + r.amount, 0)

/** Tous les mois, du premier qui compte au dernier, y compris ceux sans écriture. */
export function monthsOf(rows: Amount[]): { month: string; total: number }[] {
  const sorted = rows
    .filter((r) => r.amount > 0)
    .map((r) => r.period.slice(0, 7))
    .toSorted()
  const last = sorted.at(-1)
  const months: { month: string; total: number }[] = []
  for (let month = sorted[0]; month && last && month <= last; month = monthAfter(month, 1))
    months.push({ month, total: totalOf(rows, month) })
  return months
}
