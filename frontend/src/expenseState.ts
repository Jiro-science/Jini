import type { ExpenseItem } from './api'

// Où en est une dépense, en un mot : son paiement dès qu'il existe, sinon sa validation. L'état
// est toujours écrit, la couleur ne fait que l'appuyer.

type Tone = 'ok' | 'attente' | 'ko' | 'info' | ''
type State = { label: string; tone: Tone; detail?: string }

const STATUS: Record<ExpenseItem['status'], State> = {
  submitted: { label: 'À valider', tone: 'attente' },
  partially_approved: {
    label: 'Seconde validation',
    tone: 'attente',
    detail: 'Première validation faite, une seconde est attendue.',
  },
  approved: { label: 'Approuvée', tone: 'ok' },
  rejected: { label: 'Refusée', tone: 'ko' },
  blocked: {
    label: 'Bloquée',
    tone: 'ko',
    detail: 'Personne ne peut la valider : une alerte a été envoyée.',
  },
}

const PAYMENT: Record<NonNullable<ExpenseItem['payment_status']>, State> = {
  to_pay: { label: 'À payer', tone: 'info' },
  overdue: {
    label: 'En retard',
    tone: 'ko',
    detail: "L'échéance est passée sans paiement.",
  },
  paid: { label: 'Payée', tone: 'ok' },
  cancelled: { label: 'Paiement annulé', tone: '' },
  blocked: {
    label: 'Paiement bloqué',
    tone: 'ko',
    detail: 'Personne ne peut la payer : une alerte a été envoyée.',
  },
}

/** À partir du seul code, comme sur une carte de la messagerie. */
export const expenseLabel = (code: string) =>
  (({ ...PAYMENT, ...STATUS }) as Record<string, State>)[code]?.label ?? ''

export function expenseState(e: ExpenseItem): State {
  return e.payment_status ? PAYMENT[e.payment_status] : STATUS[e.status]
}
