import { ApiError, type ExpenseItem } from './api'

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
    detail: 'Personne ne peut la valider : une alerte a été envoyée.',
  },
  cancelled: { label: 'Annulée', tone: '' },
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
    detail: 'Personne ne peut la payer : une alerte a été envoyée.',
  },
}

/** À partir du seul code, comme sur une carte de la messagerie. */
export const expenseLabel = (code: string) =>
  (({ ...PAYMENT, ...STATUS }) as Record<string, State>)[code]?.label ?? ''

export function expenseState(e: ExpenseItem): State {
  return e.payment_status ? PAYMENT[e.payment_status] : STATUS[e.status]
}

/** Pourquoi un geste sur une dépense a échoué, dit simplement. */
export function expenseFailure(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'department_refused') return 'Vous ne saisissez que pour votre pôle.'
    if (error.code === 'expense_in_future') return 'Une dépense ne peut pas être datée du futur.'
    if (error.code === 'file_not_found') return 'Justificatif introuvable : renvoyez-le.'
    if (error.code === 'category_exists') return 'Cette catégorie existe déjà.'
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.code === 'expense_paid_on_future')
      return 'La date de paiement ne peut pas être dans le futur.'
    if (error.code === 'expense_cancelled_refused')
      return 'Trop tard : cette dépense est déjà validée, refusée ou annulée.'
    if (error.code === 'expense_correction_same') return 'Ce montant est déjà celui de la dépense.'
    if (error.code === 'expense_correction_refused')
      return 'Cette correction est déjà décidée, ou une autre attend le Président.'
    if (error.status === 409)
      return 'Paiement déjà réglé : une erreur se corrige par une écriture liée.'
    if (error.status === 413) return 'Justificatif trop volumineux (20 Mo au plus).'
    if (error.status === 415) return 'Format refusé : PDF, JPG, PNG, HEIC, DOCX ou XLSX.'
    if (error.status === 403) return "Cette action n'est pas ouverte pour vous."
    if (error.status === 422) return 'Vérifiez les champs : un texte est trop court ou vide.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}
