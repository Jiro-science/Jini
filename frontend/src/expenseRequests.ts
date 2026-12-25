import { ApiError, getJson, isObject, sendJson } from './api'

// Demandes de dépense (SPEC §6.C, ADR-0066). Le serveur dit ce que chacun peut faire (`can_…`) et
// calcule tous les montants ; l'écran ne fait que les montrer.

export type RequestStatus =
  | 'submitted'
  | 'partially_approved'
  | 'blocked'
  | 'rejected'
  | 'cancelled'
  | 'approved'
  | 'paying'
  | 'to_justify'
  | 'closed'
  | 'expired'

export type Funding = 'company' | 'advance' | 'refund'
export type Means = 'transfer' | 'mobile_money' | 'card' | 'cash'

export type RequestItem = {
  id: string
  description: string
  rationale: string
  department_id: string
  department: string
  category: string
  amount_original: string
  currency: string
  amount_xaf: string
  granted_xaf: string
  paid_xaf: string
  left_xaf: string
  ceiling_xaf: string
  to_return_xaf: string
  missing_xaf: string
  wanted_on: string
  funding: Funding
  beneficiary_id: string | null
  beneficiary: string | null
  payee: { id: string; name: string; kind: string; status: PayeeStatus } | null
  conflict: string | null
  conflict_reason: string | null
  objective: string | null
  program: string | null
  phase: string | null
  periodicity: string | null
  durable: boolean
  author: string
  mine: boolean
  submitted_at: string
  status: RequestStatus
  over_budget: boolean
  until: string | null
  quotes: number
  receipts: number
  installments: { due_on: string; amount_xaf: string }[]
  payments: {
    expense_id: string
    amount_xaf: string
    rationale: string
    spent_on: string
    status: 'to_pay' | 'paid' | 'cancelled'
    paid_on: string | null
    at: string
    means: Means | null
    files: number
  }[]
  steps: {
    kind: string
    by: string | null
    at: string
    reason: string | null
    until: string | null
    spent_xaf: string | null
  }[]
  surpluses: { id: string; amount_xaf: string; rationale: string; status: RequestStatus }[]
  surplus_of_id: string | null
  shared_with: string[]
  commitment_id: string | null
  /** Pour la finance : quand verser la suite. */
  pay_by: string | null
  can_decide: boolean
  can_withdraw: boolean
  can_add: boolean
  can_pay: boolean
  can_justify: boolean
  can_return: boolean
  can_close: boolean
  can_extend: boolean
  can_ask_more: boolean
  can_make_asset: boolean
}

export type PayeeStatus = 'to_verify' | 'verified' | 'archived'
export type Payee = {
  id: string
  name: string
  kind: 'company' | 'person'
  status: PayeeStatus
  can_change: boolean
  can_verify: boolean
  can_archive: boolean
}
export type PayeePayout = {
  method_id: string | null
  contact: string | null
  payout: {
    kind: 'bank' | 'mobile_money'
    holder: string
    rib: string | null
    operator: string | null
    phone: string | null
  } | null
}

type Named = { id: string; name: string }
export type RequestChoices = {
  people: Named[]
  departments: Named[]
  objectives: Named[]
  programs: (Named & { phases: Named[] })[]
  margin_percent: number
  deposit_max_percent: number
  expiry_days: number
}

type Body = Record<string, unknown>
const at = (id: string) => `/api/expense-requests/${encodeURIComponent(id)}`
const payeeAt = (id: string) => `/api/expense-payees/${encodeURIComponent(id)}`

export async function fetchExpenseRequests(signal?: AbortSignal): Promise<RequestItem[]> {
  const body = await getJson('/api/expense-requests', signal)
  if (!isObject(body) || !Array.isArray(body.requests)) throw new Error('Réponse inattendue')
  return body.requests as RequestItem[]
}

export async function fetchRequestChoices(signal?: AbortSignal): Promise<RequestChoices> {
  const body = await getJson('/api/expense-requests/choices', signal)
  if (!isObject(body) || !Array.isArray(body.people)) throw new Error('Réponse inattendue')
  return body as RequestChoices
}

/** Budget restant du pôle ce mois-là ; `null` si aucun budget n'est fixé. */
export async function fetchRoom(
  department: string,
  day: string,
  signal?: AbortSignal,
): Promise<number | null> {
  const query = new URLSearchParams({ department_id: department, month: day })
  const body = await getJson(`/api/expense-requests/room?${query}`, signal)
  return isObject(body) && typeof body.left_xaf === 'string' ? Number(body.left_xaf) : null
}

export const submitRequest = (body: Body) => sendJson('POST', '/api/expense-requests', body)

export type RequestAction =
  | 'approve'
  | 'reject'
  | 'withdraw'
  | 'extend'
  | 'surplus'
  | 'expenses'
  | 'pay'
  | 'justify'
  | 'return'
  | 'close'

export const actOnRequest = (id: string, action: RequestAction, body: Body = {}) =>
  sendJson('POST', `${at(id)}/${action}`, body)

export async function fetchPayees(signal?: AbortSignal): Promise<Payee[]> {
  const body = await getJson('/api/expense-payees', signal)
  if (!isObject(body) || !Array.isArray(body.payees)) throw new Error('Réponse inattendue')
  return body.payees as Payee[]
}

export async function createPayee(body: Body): Promise<Payee> {
  return (await sendJson('POST', '/api/expense-payees', body)) as Payee
}

export const changePayee = (id: string, body: Body) =>
  sendJson('POST', `${payeeAt(id)}/payout-method`, body)
export const verifyPayee = (id: string, method: string | null) =>
  sendJson('POST', `${payeeAt(id)}/verify`, { method_id: method })
export const archivePayee = (id: string, reason: string) =>
  sendJson('POST', `${payeeAt(id)}/archive`, { reason })

/** Finance seule ; chaque lecture est inscrite au journal d'audit. */
export async function readPayeePayout(id: string): Promise<PayeePayout> {
  const body = await getJson(`${payeeAt(id)}/payout`)
  if (!isObject(body) || !('payout' in body)) throw new Error('Réponse inattendue')
  return body as PayeePayout
}

// --- Mots ---

type Tone = 'ok' | 'attente' | 'ko' | 'info' | ''
export const REQUEST_STATUS: Record<RequestStatus, { label: string; tone: Tone }> = {
  submitted: { label: 'À valider', tone: 'attente' },
  partially_approved: { label: 'Seconde validation', tone: 'attente' },
  blocked: { label: 'Bloquée', tone: 'ko' },
  rejected: { label: 'Refusée', tone: 'ko' },
  cancelled: { label: 'Annulée', tone: '' },
  approved: { label: 'Accordée', tone: 'ok' },
  paying: { label: 'En cours de paiement', tone: 'info' },
  to_justify: { label: 'À justifier', tone: 'attente' },
  closed: { label: 'Clôturée', tone: '' },
  expired: { label: 'Expirée', tone: 'ko' },
}

export const FUNDING: Record<Funding, { label: string; help: string }> = {
  company: {
    label: "L'entreprise paie directement",
    help: 'La finance règle le fournisseur : rien à avancer.',
  },
  advance: {
    label: "L'entreprise me donne l'argent avant",
    help: 'Une avance de frais, à justifier après l’achat.',
  },
  refund: {
    label: 'Je paie et je me fais rembourser',
    help: 'Sur votre moyen de remboursement, reçu à l’appui.',
  },
}

export const MEANS: Record<Means, string> = {
  transfer: 'Virement',
  mobile_money: 'Mobile money',
  card: "Carte de l'entreprise",
  cash: 'Espèces',
}

export const PERIODICITY: Record<string, string> = {
  monthly: 'Chaque mois',
  quarterly: 'Chaque trimestre',
  yearly: 'Chaque année',
}

export const PAYEE_STATUS: Record<PayeeStatus, { label: string; tone: Tone }> = {
  to_verify: { label: 'À vérifier', tone: 'attente' },
  verified: { label: 'Vérifié', tone: 'ok' },
  archived: { label: 'Archivé', tone: '' },
}

/** Ce qui attend un geste de cette personne, sans compter ce qu'elle pourrait faire un jour. */
export function requestNeedsMe(r: RequestItem): boolean {
  return (
    r.can_decide ||
    r.can_return ||
    r.can_justify ||
    r.can_make_asset ||
    (r.can_pay && (r.pay_by !== null || Number(r.missing_xaf) > 0)) ||
    (r.can_close && r.status === 'to_justify')
  )
}

const SAID = new Set([
  'expense_request_pay_refused',
  'expense_request_close_refused',
  'expense_request_extend_refused',
  'expense_request_approve_refused',
  'expense_request_reject_refused',
  'expense_request_withdraw_refused',
  'installments_refused',
  'justify_refused',
  'return_refused',
  'payee_change_refused',
  'payee_verify_refused',
])
const FAILURES: Record<string, string> = {
  department_refused: 'Vous ne demandez que pour votre pôle.',
  wanted_in_past: 'La date souhaitée est passée : choisissez aujourd’hui ou plus tard.',
  payee_to_verify: "Ses coordonnées ne sont pas vérifiées : vérifiez d'abord le bénéficiaire.",
  payee_changed: 'Les coordonnées viennent de changer : relisez-les avant de vérifier.',
  payee_exists: 'Ce bénéficiaire existe déjà : choisissez-le dans la liste.',
  payee_in_use: 'Une demande en cours le concerne : il s’archive une fois la demande terminée.',
  payee_not_found: 'Ce bénéficiaire a été archivé : choisissez-en un autre.',
  payout_not_payable: 'Aucun paiement en cours pour ce bénéficiaire.',
  receipt_required: 'Joignez au moins un reçu.',
  payment_receipt_required: 'Joignez un justificatif avant de payer.',
  surplus_refused: 'Un surplus se demande sur une demande en cours, un à la fois.',
  expense_in_future: 'La date ne peut pas être dans le futur.',
  expense_paid_on_future: 'La date ne peut pas être dans le futur.',
  expense_paid_refused: 'La finance paie, jamais à une personne concernée par la dépense.',
  file_not_found: 'Fichier introuvable : renvoyez-le.',
  reauthentication_required: "Rien n'a été enregistré : confirmez d'abord que c'est bien vous.",
}

export function requestFailure(error: unknown): string {
  if (error instanceof ApiError) {
    const code = error.code ?? ''
    if (FAILURES[code]) return FAILURES[code]
    // Ces refus-là sont expliqués par la règle elle-même.
    if (SAID.has(code) && error.reason)
      return /[.!?]$/.test(error.reason) ? error.reason : `${error.reason}.`
    if (error.status === 403) return "Cette action n'est pas ouverte pour vous."
    if (error.status === 409) return "Quelqu'un vient de changer cette demande : relisez-la."
    if (error.status === 413) return 'Fichier trop volumineux (20 Mo au plus).'
    if (error.status === 415) return 'Format refusé : PDF, JPG, PNG, HEIC, DOCX ou XLSX.'
    if (error.status === 422)
      return 'Vérifiez les champs : un montant, une date ou un texte manque.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

/** « /expenses#demande-… » ouvre une demande, « /expenses#demandes » leur liste. */
export const requestPath = (id?: string) => `/expenses#${id ? `demande-${id}` : 'demandes'}`
export const requestInAddress = () =>
  /^#demande-([0-9a-f-]{36})$/.exec(window.location.hash)?.[1] ?? null
export const requestsInAddress = () => /^#demande(s$|-)/.test(window.location.hash)

/** « 25 000 » ou « 12,50 », comme le serveur l'attend. */
export const plainAmount = (text: string) => text.replace(/\s/g, '').replace(',', '.')
