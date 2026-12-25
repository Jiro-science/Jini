// Appels à l'API de Jini (même origine). La session est un cookie HttpOnly : aucun jeton n'est
// jamais manipulé par le frontend, sauf le jeton CSRF de la session, joint aux requêtes
// modifiantes dans l'en-tête X-CSRF-Token.

import { call } from './busy'
import { confirmIdentity } from './identity'
import {
  collect,
  expect,
  expected,
  forget,
  isAhead,
  keep,
  known as knownAlready,
  memoryAge,
  peek,
  recalled,
} from './memory'
import { leaveAccount } from './session'

export type Account = {
  // Prénom de la personne connectée ; null sans fiche d'annuaire.
  given_name: string | null
  user_id: string
  family_name: string | null
  email: string | null
  // Choix de photo en cours ; null : initiales.
  photo: string | null
  connected_at: string
  session_expires_at: string
  previous_login_at: string | null
  functions: string[]
  capacities: string[]
  // Salarié, ou l'a été : il a (ou aura) des fiches de paie.
  employed: boolean
  permissions: string[]
  // Rôle sensible connecté sans passkey : seules les permissions de base restent ouvertes.
  passkey_required: boolean
  // Passkeys enregistrées (null : inconnu). Un rôle sensible en exige deux (D19, ADR-0023).
  passkey_count: number | null
  second_passkey_required: boolean
  // Une initialisation attend la confirmation ou la contestation de la personne (ADR-0022).
  bootstrap_review_pending: boolean
}

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

export class NotSignedInError extends Error {}

export function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

export async function fetchAccount(signal?: AbortSignal): Promise<Account> {
  return asAccount(await getJson('/api/me', signal))
}

/** Relève à nouveau ses passkeys dans Zitadel, après en avoir ajouté une (ADR-0023). */
export async function refreshPasskeys(): Promise<Account> {
  return asAccount(await sendJson('POST', '/api/me/passkeys/refresh', {}))
}

// Page d'ajout d'une passkey de Zitadel, pour la personne connectée (redirection par l'API).
export const PASSKEY_SETUP_URL = '/api/me/passkeys/setup'

function asAccount(body: unknown): Account {
  if (
    !isObject(body) ||
    typeof body.connected_at !== 'string' ||
    typeof body.session_expires_at !== 'string' ||
    !(body.previous_login_at === null || typeof body.previous_login_at === 'string') ||
    !isStringList(body.functions) ||
    !isStringList(body.capacities) ||
    !isStringList(body.permissions) ||
    typeof body.passkey_required !== 'boolean' ||
    !(body.passkey_count === null || typeof body.passkey_count === 'number') ||
    typeof body.second_passkey_required !== 'boolean' ||
    typeof body.bootstrap_review_pending !== 'boolean'
  ) {
    throw new Error('Réponse inattendue')
  }
  return {
    given_name: typeof body.given_name === 'string' ? body.given_name : null,
    user_id: typeof body.user_id === 'string' ? body.user_id : '',
    family_name: typeof body.family_name === 'string' ? body.family_name : null,
    email: typeof body.email === 'string' ? body.email : null,
    photo: typeof body.photo === 'string' ? body.photo : null,
    connected_at: body.connected_at,
    session_expires_at: body.session_expires_at,
    previous_login_at: body.previous_login_at,
    functions: body.functions,
    capacities: body.capacities,
    employed: body.employed === true,
    permissions: body.permissions,
    passkey_required: body.passkey_required,
    passkey_count: body.passkey_count,
    second_passkey_required: body.second_passkey_required,
    bootstrap_review_pending: body.bootstrap_review_pending,
  }
}

export async function fetchCsrfToken(): Promise<string> {
  const response = await call('/api/auth/session', { credentials: 'same-origin' })
  if (response.status === 401) throw new NotSignedInError()
  const body: unknown = await response.json()
  if (!isObject(body) || typeof body.csrf_token !== 'string') {
    throw new Error('Réponse inattendue')
  }
  return body.csrf_token
}

const PASSIVE = { 'X-Jini-Passive': '1' }

/** Quand la session se fermera, sans la prolonger (`awake` : la personne est là, elle repart pour la
 * durée entière). Null : elle est fermée. */
export async function sessionEnd(
  awake = false,
): Promise<{ closesAt: number; expiresAt: number } | null> {
  const response = await call('/api/auth/session', {
    credentials: 'same-origin',
    headers: awake ? {} : PASSIVE,
  })
  if (response.status === 401) return null
  const body: unknown = await response.json()
  if (!isObject(body) || typeof body.closes_at !== 'string' || typeof body.expires_at !== 'string')
    throw new Error('Réponse inattendue')
  return { closesAt: Date.parse(body.closes_at), expiresAt: Date.parse(body.expires_at) }
}

/** Qui est connecté en ce moment, et depuis quand, sans prolonger la session. */
export async function whoIsHere(): Promise<{ user: string; since: string } | null> {
  const response = await call('/api/me', { credentials: 'same-origin', headers: PASSIVE })
  if (!response.ok) return null
  const account = asAccount(await response.json())
  return { user: account.user_id, since: account.connected_at }
}

/** Ferme la session Jini, puis renvoie l'adresse de déconnexion de Zitadel. */
export async function signOut(): Promise<string> {
  // Plus de notification sur un appareil dont on se déconnecte ; un échec n'empêche pas de partir.
  const { disableDevice } = await import('./messaging/device')
  await disableDevice().catch(() => undefined)
  const response = await call('/api/auth/logout', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'X-CSRF-Token': await fetchCsrfToken() },
  })
  if (!response.ok) throw new Error('Déconnexion impossible')
  leaveAccount()
  const body: unknown = await response.json()
  if (!isObject(body) || typeof body.logout_url !== 'string') {
    throw new Error('Réponse inattendue')
  }
  return body.logout_url
}

// --- Pôles, annuaire et organigramme (#20) ---

export type Department = { id: string; code: string; name: string; active: boolean }
export type DirectoryFunction = { function: string; department_id: string | null }
export type Person = {
  user_id: string
  given_name: string
  family_name: string
  functions: DirectoryFunction[]
  /** Photo choisie ; absente, les initiales. */
  photo?: string | null
}

/** Erreur de l'API avec son code stable (ex. « department_name_taken »), jamais son message. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string | null
  // Phrase du serveur, quand elle dit quoi corriger (modèle refusé, fichier de paie…).
  readonly reason: string | null

  constructor(status: number, code: string | null, reason: string | null = null) {
    super(`API ${status}`)
    this.status = status
    this.code = code
    this.reason = reason
  }
}

/** Pourquoi une page ne s'affiche pas : hors session, fermée à cette personne, ou en panne. */
export function unavailable(error: unknown): { type: 'signed-out' | 'forbidden' | 'error' } {
  if (error instanceof NotSignedInError) return { type: 'signed-out' }
  return { type: error instanceof ApiError && error.status === 403 ? 'forbidden' : 'error' }
}

export async function getJson(path: string, signal?: AbortSignal): Promise<unknown> {
  const known = recalled(path)
  if (known) return known.body
  if (isAhead()) {
    if (!knownAlready(path)) expect(path, read(path, undefined, PASSIVE))
    return peek(path) ?? expected(path)
  }
  const already = collect(path)
  if (already) {
    // Ce qui a échoué d'avance se redemande : la page reçoit la vraie réponse.
    const body = await already.catch(() => read(path, signal))
    signal?.throwIfAborted()
    return body
  }
  return read(path, signal)
}

async function read(
  path: string,
  signal?: AbortSignal,
  headers?: Record<string, string>,
): Promise<unknown> {
  const asked = memoryAge()
  const response = await call(path, { signal, credentials: 'same-origin', headers })
  if (response.status === 401) {
    forget()
    throw new NotSignedInError()
  }
  if (!response.ok) throw new ApiError(response.status, null)
  const body: unknown = await response.json()
  keep(path, body, asked)
  return body
}

/** Émis après chaque action enregistrée par le serveur : les compteurs se relisent. */
export const CHANGE_EVENT = 'jini:change'

/** Envoie ; si le serveur veut d'abord savoir que c'est bien la personne, le lui demande puis renvoie
 * la même chose, une seule fois. Refusée avant tout traitement, la première n'a rien enregistré. */
async function sensitive(send: () => Promise<Response>): Promise<Response> {
  const response = await send()
  if (response.status !== 403) return response
  const payload: unknown = await response
    .clone()
    .json()
    .catch(() => null)
  const detail = isObject(payload) ? payload.detail : null
  if (!isObject(detail) || detail.code !== 'reauthentication_required') return response
  return (await confirmIdentity()) ? send() : response
}

/** L'erreur à lever pour une réponse refusée, avec le code et la phrase du serveur. */
async function refusal(response: Response): Promise<Error> {
  if (response.status === 401) return new NotSignedInError()
  const payload: unknown = await response.json().catch(() => null)
  const detail = isObject(payload) ? payload.detail : null
  const code = isObject(detail) && typeof detail.code === 'string' ? detail.code : null
  const reason = isObject(detail) && typeof detail.message === 'string' ? detail.message : null
  return new ApiError(response.status, code, reason)
}

// Envois en cours. Rien ne s'efface dans Jini : un double clic ne doit rien créer en double, donc
// la même demande, refaite avant la réponse, attend la première.
const sending = new Map<string, Promise<unknown>>()

export function sendJson(
  method: 'POST' | 'PATCH' | 'PUT',
  path: string,
  body: unknown,
): Promise<unknown> {
  const key = `${method} ${path} ${JSON.stringify(body)}`
  const same = sending.get(key)
  if (same) return same
  const request = sendOnce(method, path, body).finally(() => sending.delete(key))
  sending.set(key, request)
  return request
}

/** Un envoi en JSON, avec le jeton de la session du moment. */
const post = (path: string, body: unknown, method = 'POST') =>
  sensitive(async () =>
    call(path, {
      method,
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': await fetchCsrfToken() },
      body: JSON.stringify(body),
    }),
  )

async function sendOnce(
  method: 'POST' | 'PATCH' | 'PUT',
  path: string,
  body: unknown,
): Promise<unknown> {
  const response = await post(path, body, method)
  if (!response.ok) throw await refusal(response)
  // Avant la relecture qui suit : aucune page ne remontre un chiffre d'avant.
  forget()
  const payload: unknown = await response.json().catch(() => null)
  window.dispatchEvent(new Event(CHANGE_EVENT))
  return payload
}

function isDepartment(value: unknown): value is Department {
  return (
    isObject(value) &&
    typeof value.id === 'string' &&
    typeof value.code === 'string' &&
    typeof value.name === 'string' &&
    typeof value.active === 'boolean'
  )
}

function isPerson(value: unknown): value is Person {
  return (
    isObject(value) &&
    typeof value.user_id === 'string' &&
    typeof value.given_name === 'string' &&
    typeof value.family_name === 'string' &&
    Array.isArray(value.functions) &&
    value.functions.every(
      (f: unknown) =>
        isObject(f) &&
        typeof f.function === 'string' &&
        (f.department_id === null || typeof f.department_id === 'string'),
    )
  )
}

export async function fetchDepartments(signal?: AbortSignal): Promise<Department[]> {
  const body = await getJson('/api/departments', signal)
  if (!isObject(body) || !Array.isArray(body.departments) || !body.departments.every(isDepartment))
    throw new Error('Réponse inattendue')
  return body.departments
}

export async function fetchDirectory(signal?: AbortSignal): Promise<Person[]> {
  const body = await getJson('/api/directory', signal)
  if (!isObject(body) || !Array.isArray(body.people) || !body.people.every(isPerson))
    throw new Error('Réponse inattendue')
  return body.people
}

export async function createDepartment(name: string, rationale: string): Promise<Department> {
  const body = await sendJson('POST', '/api/departments', { name, rationale })
  if (!isDepartment(body)) throw new Error('Réponse inattendue')
  return body
}

export async function updateDepartment(
  id: string,
  change: { name?: string; active?: boolean },
  rationale: string,
): Promise<Department> {
  const body = await sendJson('PATCH', `/api/departments/${encodeURIComponent(id)}`, {
    ...change,
    rationale,
  })
  if (!isDepartment(body)) throw new Error('Réponse inattendue')
  return body
}

// --- Confirmation de l'initialisation (#16, ADR-0022) ---

export type RunStatus = 'pending' | 'confirmed' | 'contested'
export type ReviewOutcome = 'confirmed' | 'contested'
export type ReviewedPerson = {
  given_name: string
  family_name: string
  email: string | null
  functions: { function: string; department: string | null; since: string }[]
  capacities: { capacity: string; since: string }[]
}
export type BootstrapReview = {
  run_id: string
  file_sha256: string
  executed_at: string
  status: RunStatus
  my_review: ReviewOutcome | null
  can_review: boolean
  people: ReviewedPerson[]
}

const RUN_STATUSES: readonly string[] = ['pending', 'confirmed', 'contested']

function isReviewedPerson(value: unknown): value is ReviewedPerson {
  return (
    isObject(value) &&
    typeof value.given_name === 'string' &&
    typeof value.family_name === 'string' &&
    (value.email === null || typeof value.email === 'string') &&
    Array.isArray(value.functions) &&
    value.functions.every(
      (f: unknown) =>
        isObject(f) &&
        typeof f.function === 'string' &&
        (f.department === null || typeof f.department === 'string') &&
        typeof f.since === 'string',
    ) &&
    Array.isArray(value.capacities) &&
    value.capacities.every(
      (c: unknown) => isObject(c) && typeof c.capacity === 'string' && typeof c.since === 'string',
    )
  )
}

function asBootstrapReview(body: unknown): BootstrapReview {
  if (
    !isObject(body) ||
    typeof body.run_id !== 'string' ||
    typeof body.file_sha256 !== 'string' ||
    typeof body.executed_at !== 'string' ||
    typeof body.status !== 'string' ||
    !RUN_STATUSES.includes(body.status) ||
    !(
      body.my_review === null ||
      body.my_review === 'confirmed' ||
      body.my_review === 'contested'
    ) ||
    typeof body.can_review !== 'boolean' ||
    !Array.isArray(body.people) ||
    !body.people.every(isReviewedPerson)
  ) {
    throw new Error('Réponse inattendue')
  }
  return body as BootstrapReview
}

/** Lit l'initialisation à examiner. L'API répond 404 à qui n'a pas à la voir. */
export async function fetchBootstrapReview(signal?: AbortSignal): Promise<BootstrapReview> {
  const response = await call('/api/bootstrap/review', { signal, credentials: 'same-origin' })
  if (response.status === 401) throw new NotSignedInError()
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null)
    const detail = isObject(payload) ? payload.detail : null
    const code = isObject(detail) && typeof detail.code === 'string' ? detail.code : null
    throw new ApiError(response.status, code)
  }
  return asBootstrapReview(await response.json())
}

export async function confirmBootstrap(runId: string): Promise<BootstrapReview> {
  return asBootstrapReview(
    await sendJson('POST', '/api/bootstrap/review/confirm', { run_id: runId }),
  )
}

export async function contestBootstrap(runId: string, reason: string): Promise<BootstrapReview> {
  return asBootstrapReview(
    await sendJson('POST', '/api/bootstrap/review/contest', { run_id: runId, reason }),
  )
}

// --- Justificatifs (#21, SPEC §4.7) ---

export type StoredFile = {
  id: string
  name: string
  kind: string
  size_bytes: number
  uploaded_at: string
}

// Liste blanche (le serveur vérifie le type réel ; ceci ne sert qu'au sélecteur de fichiers).
export const FILE_ACCEPT =
  '.pdf,.jpg,.jpeg,.png,.heic,.heif,.docx,.xlsx,application/pdf,image/jpeg,image/png,image/heic'

/** Les mêmes types, un par bouton. */
export const CAMERA_ACCEPT = 'image/*'
export const PHOTO_ACCEPT = 'image/jpeg,image/png,image/heic'
export const DOCUMENT_ACCEPT =
  '.pdf,.docx,.xlsx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

function isStoredFile(value: unknown): value is StoredFile {
  return (
    isObject(value) &&
    typeof value.id === 'string' &&
    typeof value.name === 'string' &&
    typeof value.kind === 'string' &&
    typeof value.size_bytes === 'number' &&
    typeof value.uploaded_at === 'string'
  )
}

export async function fetchMyFiles(signal?: AbortSignal): Promise<StoredFile[]> {
  const body = await getJson('/api/files', signal)
  if (!isObject(body) || !Array.isArray(body.files) || !body.files.every(isStoredFile))
    throw new Error('Réponse inattendue')
  return body.files
}

/** Envoie le fichier brut ; le nom d'origine part encodé dans l'en-tête X-File-Name. */
/** Sa photo de l'organigramme ; `null` la retire. */
export async function setPhoto(fileId: string | null): Promise<void> {
  await sendJson('PUT', '/api/account/photo', { file_id: fileId })
}

export async function uploadFile(file: File): Promise<StoredFile> {
  const response = await call('/api/files', {
    method: 'POST',
    credentials: 'same-origin',
    headers: {
      'Content-Type': 'application/octet-stream',
      'X-CSRF-Token': await fetchCsrfToken(),
      'X-File-Name': encodeURIComponent(file.name),
    },
    body: file,
  })
  if (response.status === 401) throw new NotSignedInError()
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = isObject(payload) ? payload.detail : null
    const code = isObject(detail) && typeof detail.code === 'string' ? detail.code : null
    throw new ApiError(response.status, code)
  }
  if (!isStoredFile(payload)) throw new Error('Réponse inattendue')
  return payload
}

/** Lien temporaire à usage unique vers le fichier (RG-19). */
export async function fileLink(id: string): Promise<string> {
  const body = await sendOnce('POST', `/api/files/${encodeURIComponent(id)}/link`, {})
  if (!isObject(body) || typeof body.url !== 'string' || !body.url.startsWith('/api/files/'))
    throw new Error('Réponse inattendue')
  return body.url
}

// Justificatifs d'une fiche (dépense, bien), pour qui voit la fiche.
export type ReceiptModule = 'expenses' | 'expense-requests' | 'assets' | 'capital/movements'

export async function fetchReceipts(
  module: ReceiptModule,
  id: string,
  signal?: AbortSignal,
): Promise<StoredFile[]> {
  const body = await getJson(`/api/${module}/${encodeURIComponent(id)}/files`, signal)
  if (!isObject(body) || !Array.isArray(body.files) || !body.files.every(isStoredFile))
    throw new Error('Réponse inattendue')
  return body.files
}

export async function receiptLink(module: ReceiptModule, id: string, file: string) {
  const path = `/api/${module}/${encodeURIComponent(id)}/files/${encodeURIComponent(file)}/link`
  const body = await sendOnce('POST', path, {})
  const base = `/api/${module}/files/download/`
  if (!isObject(body) || typeof body.url !== 'string' || !body.url.startsWith(base))
    throw new Error('Réponse inattendue')
  return body.url
}

export async function addAssetFiles(id: string, fileIds: string[]): Promise<void> {
  await sendJson('POST', `/api/assets/${encodeURIComponent(id)}/files`, { file_ids: fileIds })
}

// --- Capital (#84, SPEC §5.2, §6.B) ---

export type CapitalPosition = {
  shareholder_id: string
  name: string
  // Rang d'enregistrement : la couleur de la personne dans les graphiques.
  rank: number
  shares: number
  percent: string
  subscribed_xaf: string | null
  paid_xaf: string | null
  remaining_xaf: string | null
  next_due: string | null
}

export type CapitalMovement = {
  id: string
  type: string
  status: string
  shareholder_id: string
  from_shareholder_id: string | null
  shares: number
  currency: string
  amount_original: string
  amount_xaf: string
  unit_price: string | null
  due_date: string | null
  occurred_on: string
  rationale: string
  proposed_at: string
  file_ids: string[]
  can_validate: boolean
  can_oppose: boolean
  blocked: boolean
  /** Validé : dernier moment pour s'opposer. */
  objection_until: string | null
  /** Suspendu ou refusé : par qui, et pourquoi. */
  refusal: { by: string; reason: string; at: string } | null
  mine: boolean
  verified_by_me: boolean
  contested: boolean
}

export type CapitalView = {
  total_shares: number
  positions: CapitalPosition[]
  movements: CapitalMovement[]
  detail: boolean
  my_shareholder_id: string | null
  objection_days: number
  history: { at: string; total_shares: number }[]
}

export type Contribution = {
  shareholder_id: string
  name: string
  rank: number
  shares: number
  promised_xaf: string
  paid_xaf: string
  remaining_xaf: string
  percent: string | null
  payments: {
    id: string
    type: string
    occurred_on: string
    amount_xaf: string
    rationale: string
    files: number
  }[]
}
export type ContributionStage = {
  key: string
  title: string | null
  program: string | null
  why: string | null
  started_on: string
  // null : la personne ne voit que ses propres apports.
  paid_xaf: string | null
  contributions: Contribution[]
}

export async function fetchContributions(
  signal?: AbortSignal,
): Promise<{ everyone: boolean; stages: ContributionStage[] }> {
  const body = await getJson('/api/capital/contributions', signal)
  if (!isObject(body) || !Array.isArray(body.stages) || typeof body.everyone !== 'boolean')
    throw new Error('Réponse inattendue')
  return body as unknown as { everyone: boolean; stages: ContributionStage[] }
}

export type CapitalPerson = {
  user_id: string
  name: string
  shareholder_id: string | null
  // Donné à qui propose un mouvement : le prix fondateur d'une levée.
  kind?: string | null
}

export async function fetchCapital(signal?: AbortSignal): Promise<CapitalView> {
  const body = await getJson('/api/capital', signal)
  if (
    !isObject(body) ||
    typeof body.total_shares !== 'number' ||
    !Array.isArray(body.positions) ||
    !Array.isArray(body.movements) ||
    typeof body.detail !== 'boolean'
  )
    throw new Error('Réponse inattendue')
  return body as unknown as CapitalView
}

export async function fetchCapitalPeople(): Promise<CapitalPerson[]> {
  const body = await getJson('/api/capital/people')
  if (!isObject(body) || !Array.isArray(body.people)) throw new Error('Réponse inattendue')
  return body.people as CapitalPerson[]
}

export async function registerShareholder(userId: string, kind: string): Promise<void> {
  await sendJson('POST', '/api/capital/shareholders', { user_id: userId, kind })
}

export async function proposeMovement(
  movement: Record<string, unknown>,
): Promise<{ id: string; blocked: boolean }> {
  return (await sendJson('POST', '/api/capital/movements', movement)) as {
    id: string
    blocked: boolean
  }
}

export async function actOnMovement(
  id: string,
  action: 'validate' | 'reject' | 'oppose',
  reason?: string,
): Promise<void> {
  await sendJson(
    'POST',
    `/api/capital/movements/${encodeURIComponent(id)}/${action}`,
    reason === undefined ? {} : { reason },
  )
}

// --- Vérification des lignes et signalements (#86) ---

export type CapitalReport = {
  id: string
  movement_id: string
  kind: string
  reason: string
  status: string
  author: string
  handler: string | null
  to_decision_register: boolean
  created_at: string
  can_handle: boolean
  messages: { author: string; body: string; sent_at: string }[]
}

export async function verifyLine(id: string): Promise<void> {
  await sendJson('POST', `/api/capital/movements/${encodeURIComponent(id)}/verify`, {})
}

export async function reportLine(id: string, kind: string, reason: string): Promise<void> {
  await sendJson('POST', `/api/capital/movements/${encodeURIComponent(id)}/reports`, {
    kind,
    reason,
  })
}

export async function fetchCapitalReports(): Promise<CapitalReport[]> {
  const body = await getJson('/api/capital/reports')
  if (!isObject(body) || !Array.isArray(body.reports)) throw new Error('Réponse inattendue')
  return body.reports as CapitalReport[]
}

export async function changeReport(id: string, status: string, reason?: string): Promise<void> {
  await sendJson('POST', `/api/capital/reports/${encodeURIComponent(id)}/status`, {
    status,
    reason,
  })
}

export async function postReportMessage(id: string, body: string): Promise<void> {
  await sendJson('POST', `/api/capital/reports/${encodeURIComponent(id)}/messages`, { body })
}

// --- Import de l'Excel du registre (#88) ---

export type ImportRow = { line: number; values: Record<string, unknown>; problems: string[] }

export async function previewImport(
  fileId: string,
): Promise<{ rows: ImportRow[]; problems: string[] }> {
  const body = await sendJson('POST', '/api/capital/import/preview', { file_id: fileId })
  if (!isObject(body) || !Array.isArray(body.rows) || !Array.isArray(body.problems))
    throw new Error('Réponse inattendue')
  return { rows: body.rows as ImportRow[], problems: body.problems as string[] }
}

// Classeur réel « COMPTA » : aperçu feuille par feuille, rien n'est écrit.
export type WorkbookLine = {
  line: number
  label: string
  known: boolean
  amounts: Record<string, string | null>
  texts: Record<string, string>
  problems: string[]
}
export type WorkbookTable = {
  sheet: string
  header_row: number
  kind: string
  status: string
  columns: string[]
  lines: WorkbookLine[]
  problems: string[]
}

// Paramètres saisis à l'import (ADR-0035) ; le serveur refait tous les calculs.
export type WorkbookSettings = {
  share_value?: string
  phase_prices: Record<string, string>
  charges_nature?: string
  charges_rationale?: string
  occurred_on?: string
  excess: { sheet: string; line: number; choice: string; rationale: string }[]
}
export type WorkbookPlanLine = {
  sheet: string
  line: number
  kind: string
  amount: string
  excess: string
  excess_choice: string | null
  subscribe: { shares: number; unit_price: string; subscribed: string; paid: string }[]
  promised: Record<string, number>
  ready: boolean
  blocking: string[]
}
export type WorkbookPreviewData = {
  tables: WorkbookTable[]
  problems: string[]
  phases: string[]
  plan: WorkbookPlanLine[]
  already_imported: boolean
}

export async function previewWorkbook(
  fileId: string,
  settings?: WorkbookSettings,
): Promise<WorkbookPreviewData> {
  const body = await sendJson('POST', '/api/capital/import/workbook/preview', {
    file_id: fileId,
    ...(settings ? { settings } : {}),
  })
  if (!isObject(body) || !Array.isArray(body.tables) || !Array.isArray(body.plan))
    throw new Error('Réponse inattendue')
  return body as unknown as WorkbookPreviewData
}

export async function commitWorkbook(
  fileId: string,
  settings: WorkbookSettings,
  rationale: string,
): Promise<{ movements: number; kept: number }> {
  const body = await sendJson('POST', '/api/capital/import/workbook', {
    file_id: fileId,
    settings,
    rationale,
  })
  if (!isObject(body) || typeof body.movements !== 'number') throw new Error('Réponse inattendue')
  return { movements: body.movements, kept: Number(body.kept) }
}

export async function commitImport(fileId: string, lines: number[]): Promise<{ created: number }> {
  const body = await sendJson('POST', '/api/capital/import', { file_id: fileId, lines })
  if (!isObject(body) || typeof body.created !== 'number') throw new Error('Réponse inattendue')
  return { created: body.created }
}

// --- À faire pour moi (#22) ---

export type TodoTask = {
  kind: string
  path: string
  resource_id: string | null
  due_at: string | null
  /** Dépense à valider : de quoi décider sans ouvrir la fiche. */
  expense?: {
    description: string
    author: string
    department: string
    amount_xaf: string
    files: number
  } | null
}
export type Todo = { tasks: TodoTask[]; dashboard: { my_shares: number; total_shares: number } }

export async function fetchTodo(signal?: AbortSignal): Promise<Todo> {
  const body = await getJson('/api/todo', signal)
  if (!isObject(body) || !Array.isArray(body.tasks) || !isObject(body.dashboard))
    throw new Error('Réponse inattendue')
  return body as unknown as Todo
}

// --- Registre des décisions minimal (#17) ---

export type DecisionItem = {
  id: string
  decided_on: string
  title: string
  summary: string
  capital_movement_id: string | null
  capital_outcome: string | null
  target_type?: string | null
  target_outcome?: string | null
  appointments?: {
    kind: string
    person: string
    function: string | null
    capacity: string | null
  }[]
  rights?: { role: string; permission: string; granted: boolean }[]
  form?: string | null
  grounds?: string | null
  participants?: string[]
  links?: { target_type: string; target_id: string; label: string }[]
  recorded_by: string
  effective: boolean
  can_confirm: boolean
}

// Droits des rôles (porteur, 18/11/2026) : rôles et droits que l'on peut régler par décision.
export async function fetchRightOptions(
  signal?: AbortSignal,
): Promise<{ roles: string[]; permissions: string[] }> {
  const body = await getJson('/api/decisions', signal)
  if (!isObject(body) || !Array.isArray(body.right_roles) || !Array.isArray(body.right_permissions))
    throw new Error('Réponse inattendue')
  return { roles: body.right_roles as string[], permissions: body.right_permissions as string[] }
}

export async function fetchDecisions(signal?: AbortSignal): Promise<DecisionItem[]> {
  const body = await getJson('/api/decisions', signal)
  if (!isObject(body) || !Array.isArray(body.decisions)) throw new Error('Réponse inattendue')
  return body.decisions as DecisionItem[]
}

export async function recordDecision(decision: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/decisions', decision)
}

export async function confirmDecision(id: string): Promise<void> {
  await sendJson('POST', `/api/decisions/${encodeURIComponent(id)}/confirm`, {})
}

// Dépenses (SPEC §6.C, circuit §5.3).
export type ExpenseItem = {
  id: string
  department: string
  category: string
  amount_original: string
  currency: string
  // Corrections validées comprises ; `initial_xaf` : le montant d'avant, s'il a changé.
  amount_xaf: string
  initial_xaf: string | null
  spent_on: string
  due_on: string | null
  description: string
  rationale: string
  paid_by: 'company' | 'employee'
  author: string
  mine: boolean
  submitted_at: string
  status: 'submitted' | 'partially_approved' | 'approved' | 'rejected' | 'blocked' | 'cancelled'
  files: number
  rejection_reason: string | null
  can_decide: boolean
  /** Validable avec d'autres, d'un seul geste : sous le seuil de double validation. */
  can_group?: boolean
  payment_status: 'to_pay' | 'overdue' | 'paid' | 'cancelled' | 'blocked' | null
  paid_on: string | null
  cancel_reason: string | null
  // L'auteur, tant que la validation n'est pas finie.
  can_withdraw: boolean
  can_settle: boolean
  corrections: {
    id: string
    difference_xaf: string
    rationale: string
    by: string
    at: string
    status: 'proposed' | 'approved' | 'rejected' | 'blocked'
    rejection_reason: string | null
    can_decide: boolean
  }[]
  can_correct: boolean
  /** Au-delà du budget du mois : le Président valide aussi. */
  over_budget?: boolean
  /** Versement d'une demande de dépense, déjà accordé par elle. */
  request_id?: string | null
  /** Avance de frais : elle se justifie depuis sa demande, après l'achat. */
  advance?: boolean
  means?: string | null
}

export type ExpenseView = {
  expenses: ExpenseItem[]
  categories: { id: string; name: string }[]
  departments: { id: string; name: string }[]
  can_manage_categories: boolean
}

// `department` : seulement ce pôle, parmi ce que la personne voit déjà.
const ofDepartment = (id?: string) => (id ? `?department=${encodeURIComponent(id)}` : '')

export async function fetchExpenses(
  signal?: AbortSignal,
  department?: string,
): Promise<ExpenseView> {
  const body = await getJson(`/api/expenses${ofDepartment(department)}`, signal)
  if (!isObject(body) || !Array.isArray(body.expenses)) throw new Error('Réponse inattendue')
  return body as ExpenseView
}

export async function submitExpense(expense: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/expenses', expense)
}

export async function decideExpense(id: string, action: 'approve' | 'reject', reason?: string) {
  const body = reason === undefined ? {} : { reason }
  await sendJson('POST', `/api/expenses/${encodeURIComponent(id)}/${action}`, body)
}

export type Selection = { approved: string[]; refused: { id: string; reason: string }[] }

export async function approveExpenses(ids: string[]): Promise<Selection> {
  return (await sendJson('POST', '/api/expenses/approvals', { expense_ids: ids })) as Selection
}

export async function payExpense(
  id: string,
  paidOn: string,
  reference?: string,
  means?: string,
): Promise<void> {
  await sendJson('POST', `/api/expenses/${encodeURIComponent(id)}/pay`, {
    paid_on: paidOn,
    reference: reference || null,
    ...(means && { means }),
  })
}

export async function cancelExpense(id: string, reason: string): Promise<void> {
  await sendJson('POST', `/api/expenses/${encodeURIComponent(id)}/cancel`, { reason })
}

/** L'auteur annule sa propre dépense, pas encore validée. */
export async function withdrawExpense(id: string, reason: string): Promise<void> {
  await sendJson('POST', `/api/expenses/${encodeURIComponent(id)}/withdraw`, { reason })
}

// Dépense payée au mauvais montant (ADR-0055) : la finance propose, le Président décide.
export async function proposeCorrection(id: string, amount: string, rationale: string) {
  const path = `/api/expenses/${encodeURIComponent(id)}/corrections`
  await sendJson('POST', path, { amount_xaf: amount, rationale })
}

export async function decideCorrection(
  id: string,
  correction: string,
  action: 'approve' | 'reject',
  reason?: string,
) {
  const path = `/api/expenses/${encodeURIComponent(id)}/corrections/${encodeURIComponent(correction)}`
  await sendJson('POST', `${path}/${action}`, reason === undefined ? {} : { reason })
}

// Moyen de remboursement (ADR-0034) : saisi par l'employé, en entier pour la finance seule.
export type OwnPayout = {
  kind: 'bank' | 'mobile_money'
  holder: string
  operator: 'airtel' | 'moov' | null
  ending: string
  recorded_at: string
}
export type Payout = {
  kind: 'bank' | 'mobile_money'
  holder: string
  rib: string | null
  operator: 'airtel' | 'moov' | null
  phone: string | null
  recorded_at: string
}

export async function fetchOwnPayout(signal?: AbortSignal): Promise<OwnPayout | null> {
  const body = await getJson('/api/me/payout-method', signal)
  if (!isObject(body) || !('payout' in body)) throw new Error('Réponse inattendue')
  return body.payout as OwnPayout | null
}

export async function recordOwnPayout(payout: Record<string, unknown>): Promise<OwnPayout> {
  const body = await sendJson('POST', '/api/me/payout-method', payout)
  if (!isObject(body) || !isObject(body.payout)) throw new Error('Réponse inattendue')
  return body.payout as unknown as OwnPayout
}

export async function fetchExpensePayout(id: string): Promise<Payout> {
  const body = await getJson(`/api/expenses/${encodeURIComponent(id)}/payout-method`)
  if (!isObject(body) || typeof body.kind !== 'string') throw new Error('Réponse inattendue')
  return body as unknown as Payout
}

export async function addExpenseFiles(id: string, fileIds: string[]): Promise<void> {
  await sendJson('POST', `/api/expenses/${encodeURIComponent(id)}/files`, { file_ids: fileIds })
}

export async function createExpenseCategory(name: string): Promise<void> {
  await sendJson('POST', '/api/expenses/categories', { name })
}

// Recettes (SPEC §6.C).
export type RevenueItem = {
  id: string
  period: string
  category: 'sales' | 'funding_round' | 'other'
  amount_original: string
  currency: string
  amount_xaf: string
  description: string
  has_file: boolean
  corrects_id: string | null
}

export type RevenueView = {
  revenues: RevenueItem[]
  months: { period: string; sales_xaf: string; funding_round_xaf: string; other_xaf: string }[]
}

export async function fetchRevenues(signal?: AbortSignal): Promise<RevenueView> {
  const body = await getJson('/api/revenues', signal)
  if (!isObject(body) || !Array.isArray(body.revenues)) throw new Error('Réponse inattendue')
  return body as RevenueView
}

export async function recordRevenue(revenue: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/revenues', revenue)
}

// Vue de l'associé extérieur (RG-17, ADR-0032) : totaux et grosses dépenses approuvées.
export type ExpenseSummary = {
  threshold_xaf: string
  totals: { period: string; department: string; category: string; total_xaf: string }[]
  large: {
    spent_on: string
    department: string
    category: string
    amount_xaf: string
    description: string
    rationale: string
  }[]
}

export async function fetchExpenseSummary(signal?: AbortSignal): Promise<ExpenseSummary> {
  const body = await getJson('/api/expenses/summary', signal)
  if (!isObject(body) || !Array.isArray(body.totals)) throw new Error('Réponse inattendue')
  return body as ExpenseSummary
}

// --- Engagements récurrents (§6.D) ---

export type CommitmentItem = {
  id: string
  name: string
  kind: string
  referent: string
  mine: boolean
  department: string
  category: string
  rationale: string
  periodicity: 'monthly' | 'quarterly' | 'yearly'
  first_due_on: string
  auto_renew: boolean
  termination_deadline: string | null
  reminder_days: number
  status: 'active' | 'suspended' | 'stopped'
  current_amount_xaf: string | null
  next_due_on: string | null
  next_amount_xaf: string | null
  /** Du plus ancien au plus récent ; un montant remplacé reste dans l'historique. */
  amounts: {
    valid_from: string
    amount_xaf: string
    rationale: string
    recorded_at: string
    replaced: boolean
  }[]
  /** Dépenses créées avec un ancien montant (finance et Président). */
  outdated_expenses: {
    due_on: string
    amount_xaf: string
    expected_xaf: string
    paid: boolean
    // Une correction attend déjà le Président.
    correcting: boolean
  }[]
  renewal_deadline: string | null
  can_answer: boolean
}

export type Choice = { id: string; name: string }

export type CommitmentView = {
  commitments: CommitmentItem[]
  can_manage: boolean
  departments: Choice[]
  categories: Choice[]
  people: Choice[]
}

export async function fetchCommitments(signal?: AbortSignal): Promise<CommitmentView> {
  const body = await getJson('/api/commitments', signal)
  if (!isObject(body) || !Array.isArray(body.commitments)) throw new Error('Réponse inattendue')
  return body as unknown as CommitmentView
}

export async function createCommitment(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/commitments', body)
}

export async function addCommitmentAmount(
  id: string,
  body: Record<string, unknown>,
): Promise<void> {
  await sendJson('POST', `/api/commitments/${encodeURIComponent(id)}/amounts`, body)
}

export async function changeCommitmentStatus(
  id: string,
  action: 'suspend' | 'resume' | 'stop',
  reason: string,
): Promise<void> {
  await sendJson('POST', `/api/commitments/${encodeURIComponent(id)}/status`, { action, reason })
}

export async function answerRenewal(id: string, answer: 'yes' | 'no', reason?: string) {
  await sendJson('POST', `/api/commitments/${encodeURIComponent(id)}/renewal`, {
    answer,
    reason: reason || null,
  })
}

// --- Budgets mensuels par pôle (§6.C) ---

export type BudgetLine = {
  department_id: string
  department: string
  budget_xaf: string | null
  spent_xaf: string
  /** Accordé mais pas encore payé. */
  engaged_xaf?: string
  level: 'none' | 'ok' | 'warning' | 'over'
  days: { day: string; amount_xaf: string }[]
}
export type BudgetView = { month: string; lines: BudgetLine[]; can_manage: boolean }

export async function fetchBudgets(month?: string, signal?: AbortSignal): Promise<BudgetView> {
  const query = month ? `?month=${encodeURIComponent(month)}` : ''
  const body = await getJson(`/api/budgets${query}`, signal)
  if (!isObject(body) || !Array.isArray(body.lines)) throw new Error('Réponse inattendue')
  return body as unknown as BudgetView
}

export type PastBudget = {
  month: string
  department_id: string
  department: string
  budget_xaf: string | null
  spent_xaf: string
}

/** Tous les mois, du premier budget saisi au mois en cours. */
export async function fetchBudgetHistory(signal?: AbortSignal): Promise<PastBudget[]> {
  const body = await getJson('/api/budgets/history', signal)
  if (!isObject(body) || !Array.isArray(body.lines)) throw new Error('Réponse inattendue')
  return body.lines as PastBudget[]
}

export async function recordBudget(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/budgets', body)
}

// --- Prêts à l'entreprise (§6.B) ---

export type LoanItem = {
  id: string
  lender_kind: 'shareholder' | 'third_party'
  lender: string
  mine: boolean
  amount_xaf: string
  currency: string
  amount_original: string
  granted_on: string
  maturity_on: string | null
  monthly_interest_rate: string | null
  conditions: string | null
  rationale: string
  outstanding_xaf: string
  interest_paid_xaf: string
  repayments: { kind: 'principal' | 'interest'; amount_xaf: string; paid_on: string }[]
  interest_method: 'none' | 'simple' | 'compound'
  day_count: string | null
  interest_due_xaf: string | null
  pending_terms: {
    id: string
    method: string
    day_count: string
    rationale: string
    proposed_at: string
  } | null
  can_review: boolean
}
export type LoanView = {
  loans: LoanItem[]
  can_manage: boolean
  shareholders: { shareholder_id: string; name: string }[]
}

export async function fetchLoans(signal?: AbortSignal): Promise<LoanView> {
  const body = await getJson('/api/loans', signal)
  if (!isObject(body) || !Array.isArray(body.loans)) throw new Error('Réponse inattendue')
  return body as unknown as LoanView
}

export async function recordLoan(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/loans', body)
}

export async function recordRepayment(id: string, body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', `/api/loans/${encodeURIComponent(id)}/repayments`, body)
}

// --- Programmes d'investissement et levées (§6.B) ---

export type ProgramItem = {
  id: string
  name: string
  rationale: string
  phases: { id: string; position: number; name: string; rationale: string }[]
  raised_xaf: string
}
export type RoundItem = {
  id: string
  name: string
  decision_title: string
  program_id: string | null
  phase_id: string | null
  reference_price: string
  founder_price: string | null
  valuation_xaf: string | null
  opened_on: string
  rationale: string
}
export type ProgramView = { programs: ProgramItem[]; rounds: RoundItem[]; can_manage: boolean }

export async function fetchPrograms(signal?: AbortSignal): Promise<ProgramView> {
  const body = await getJson('/api/capital/programs', signal)
  if (!isObject(body) || !Array.isArray(body.programs)) throw new Error('Réponse inattendue')
  return body as unknown as ProgramView
}

export async function createProgram(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/capital/programs', body)
}

export async function createRound(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/capital/rounds', body)
}

export async function fetchDecisionChoices(
  signal?: AbortSignal,
): Promise<{ id: string; title: string; effective: boolean }[]> {
  const body = await getJson('/api/decisions', signal)
  if (!isObject(body) || !Array.isArray(body.decisions)) throw new Error('Réponse inattendue')
  return (body.decisions as Record<string, unknown>[]).map((d) => ({
    id: String(d.id),
    title: String(d.title),
    effective: d.effective === true,
  }))
}

// --- Fiche par associé (§6.B) ---

export type ShareholderSheet = {
  shareholder_id: string
  name: string
  kind: string
  mine: boolean
  shares: number
  total_shares: number
  percent: string
  subscribed_xaf: string
  paid_xaf: string
  remaining_xaf: string
  next_due: string | null
  subscriptions: {
    id: string
    occurred_on: string
    shares: number
    unit_price: string | null
    subscribed_xaf: string
    paid_xaf: string
    remaining_xaf: string
    due_date: string | null
    status: string
    funding_round: string | null
  }[]
  movements: {
    id: string
    type: string
    occurred_on: string
    shares: number
    amount_xaf: string
    status: string
    outgoing: boolean
  }[]
  programs: { program: string; paid_xaf: string }[]
  loans: { id: string; granted_on: string; amount_xaf: string; outstanding_xaf: string }[]
}

export async function fetchSheet(
  shareholderId?: string | null,
  signal?: AbortSignal,
): Promise<ShareholderSheet> {
  const query = shareholderId ? `?shareholder_id=${encodeURIComponent(shareholderId)}` : ''
  const body = await getJson(`/api/capital/sheet${query}`, signal)
  if (!isObject(body) || typeof body.shares !== 'number') throw new Error('Réponse inattendue')
  return body as unknown as ShareholderSheet
}

// --- Paramètres statutaires (SPEC §7.1, circuit 5.5) ---

export type StatutoryParameter = {
  key: string
  kind: 'percent' | 'days' | 'years' | 'date' | 'choice' | 'text'
  choices: string[]
  suggestion: string | null
  value: string | null
  since: string | null
}
export type StatutoryChange = {
  id: string
  key: string
  value: string
  decision_title: string
  rationale: string
  proposed_at: string
  status: string
  can_validate: boolean
  can_oppose: boolean
}
export type DecisionRef = { id: string; title: string; decided_on: string }
export type StatutesView = {
  parameters: StatutoryParameter[]
  changes: StatutoryChange[]
  can_propose: boolean
  decisions: DecisionRef[]
}

export async function fetchStatutes(signal?: AbortSignal): Promise<StatutesView> {
  const body = await getJson('/api/statutes', signal)
  if (!isObject(body) || !Array.isArray(body.parameters)) throw new Error('Réponse inattendue')
  return body as unknown as StatutesView
}

export async function proposeStatutoryChange(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/statutes/changes', body)
}

export async function actOnStatutoryChange(
  id: string,
  action: 'validate' | 'reject' | 'oppose',
  reason?: string,
): Promise<void> {
  const path = `/api/statutes/changes/${encodeURIComponent(id)}/${action}`
  await sendJson('POST', path, reason === undefined ? null : { reason })
}

// --- Dividendes (SPEC §6.B, RG-09) ---

export type DividendLine = {
  shareholder_id: string
  name: string
  weight: number
  amount_xaf: string
}
export type Distribution = {
  id: string
  decision_title: string
  decided_on: string | null
  fiscal_year: number
  profit_xaf: string
  reserve_allocation_xaf: string
  amount_xaf: string
  rule: string
  status: string
  lines: DividendLine[]
  can_validate: boolean
  can_oppose: boolean
  correction_reason: string | null
  can_correct: boolean
  // Présent seulement pour qui peut proposer une correction.
  proposal: {
    decision_id: string
    retained_xaf: string
    share_capital_xaf: string
    reserve_before_xaf: string
  } | null
}
export type DividendView = {
  distributions: Distribution[]
  detail: boolean
  can_propose: boolean
  statutes: {
    reserve_rate: string | null
    reserve_cap: string | null
    rule: string | null
    missing: string[]
  } | null
  decisions: DecisionRef[]
  reserve_before_xaf: string | null
}
export type DividendPreview = {
  allowed: boolean
  reason: string | null
  missing: string[]
  share_capital_xaf: string
  reserve_before_xaf: string
  minimum_reserve_xaf: string | null
  distributable_xaf: string
  nearest_exact_xaf: string | null
  lines: DividendLine[]
}

export async function fetchDividends(signal?: AbortSignal): Promise<DividendView> {
  const body = await getJson('/api/dividends', signal)
  if (!isObject(body) || !Array.isArray(body.distributions)) throw new Error('Réponse inattendue')
  return body as unknown as DividendView
}

export async function previewDividend(body: Record<string, unknown>): Promise<DividendPreview> {
  return (await sendJson('POST', '/api/dividends/preview', body)) as DividendPreview
}

export async function proposeDividend(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/dividends', body)
}

export async function actOnDividend(
  id: string,
  action: 'validate' | 'reject' | 'oppose',
  reason?: string,
): Promise<void> {
  const path = `/api/dividends/${encodeURIComponent(id)}/${action}`
  await sendJson('POST', path, reason === undefined ? null : { reason })
}

// --- Export chiffré du registre (fondateurs, SPEC §6.B) ---

/** Télécharge le classeur chiffré ; le mot de passe n'est envoyé qu'une fois, jamais gardé. */
export async function exportRegister(password: string): Promise<Blob> {
  const response = await post('/api/capital/export', { password })
  if (!response.ok) throw await refusal(response)
  return response.blob()
}

// --- Réglages courants (SPEC §7.2, RG-18) ---

export type SettingItem = {
  key: string
  kind:
    | 'xaf'
    | 'days'
    | 'megabytes'
    | 'yes_no'
    | 'months'
    | 'choice'
    | 'email'
    | 'minutes'
    | 'count'
    | 'text'
  minimum: number
  maximum: number
  choices?: string[]
  value: string | null
  source: 'jini' | 'config'
  origin?: string | null
}
export type SettingsView = {
  settings: SettingItem[]
  history: {
    key: string
    value: string
    rationale: string
    changed_by: string
    changed_at: string
  }[]
}

/** `technical` : ceux de l'administrateur technique (ADR-0062). */
export async function fetchSettings(
  signal?: AbortSignal,
  technical = false,
): Promise<SettingsView> {
  const body = await getJson(technical ? '/api/settings/technical' : '/api/settings', signal)
  if (!isObject(body) || !Array.isArray(body.settings)) throw new Error('Réponse inattendue')
  return body as unknown as SettingsView
}

export async function changeSetting(
  body: Record<string, unknown>,
  technical = false,
): Promise<void> {
  await sendJson('POST', technical ? '/api/settings/technical' : '/api/settings', body)
}

// --- Intérêts des prêts (méthode paramétrable) ---

export async function proposeInterest(
  loanId: string,
  body: Record<string, unknown>,
): Promise<void> {
  await sendJson('POST', `/api/loans/${encodeURIComponent(loanId)}/interest`, body)
}

export async function reviewInterest(
  termsId: string,
  outcome: 'approved' | 'rejected',
  reason?: string,
): Promise<void> {
  await sendJson('POST', `/api/loans/interest/${encodeURIComponent(termsId)}/review`, {
    outcome,
    reason: reason ?? null,
  })
}

// --- Rapport mensuel (SPEC §6.C, §4.5) ---

export type MonthlyAmount = { label: string; amount_xaf: string }
export type MonthlyReport = {
  month: string
  status: 'provisional' | 'final'
  closes_on: string
  first_open: string
  expenses_xaf: string
  revenues_xaf: string
  expenses_by_category: MonthlyAmount[]
  revenues_by_category: MonthlyAmount[]
  expenses_by_department: MonthlyAmount[]
  decisions: string[]
  // Vide pour un associé : le total d'un jour peut être une seule dépense.
  days: { day: string; expenses_xaf: string }[]
  series: { month: string; expenses_xaf: string; revenues_xaf: string }[]
  detail: boolean
}
/** Le même rapport sur tous les mois clôturés. */
export type ClosedReport = Pick<
  MonthlyReport,
  | 'expenses_xaf'
  | 'revenues_xaf'
  | 'expenses_by_category'
  | 'revenues_by_category'
  | 'expenses_by_department'
  | 'series'
  | 'detail'
>

export async function fetchClosedReport(signal?: AbortSignal): Promise<ClosedReport> {
  const body = await getJson('/api/monthly-report/closed', signal)
  if (!isObject(body) || !Array.isArray(body.series)) throw new Error('Réponse inattendue')
  return body as unknown as ClosedReport
}

export async function fetchMonthlyReport(
  month: string | null,
  signal?: AbortSignal,
): Promise<MonthlyReport> {
  const query = month ? `?month=${encodeURIComponent(month)}` : ''
  const body = await getJson(`/api/monthly-report${query}`, signal)
  if (!isObject(body) || !Array.isArray(body.series)) throw new Error('Réponse inattendue')
  return body as unknown as MonthlyReport
}

// --- Arrivées et départs (#19, #24) ---

export async function inviteShareholder(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/capital/shareholders/invite', body)
}

export type DepartureChecklist = {
  user_id: string
  name: string
  active: boolean
  direction_functions: { label: string }[]
  other_functions: { label: string }[]
  capacities: { label: string }[]
  commitments: { label: string }[]
  assets?: { label: string }[]
  can_close: boolean
}

export async function fetchDeparture(userId: string): Promise<DepartureChecklist> {
  const body = await getJson(`/api/people/${encodeURIComponent(userId)}/departure`)
  if (!isObject(body) || typeof body.can_close !== 'boolean') throw new Error('Réponse inattendue')
  return body as unknown as DepartureChecklist
}

export async function closeAccount(userId: string, rationale: string): Promise<void> {
  await sendJson('POST', `/api/people/${encodeURIComponent(userId)}/departure`, { rationale })
}

// --- Patrimoine (SPEC §6.E) ---

export type AssetItem = {
  id: string
  name: string
  category: string
  department: string | null
  origin: 'purchase' | 'donation' | 'in_kind_contribution'
  value_xaf: string
  acquired_on: string
  rationale: string
  state: string
  assignee: string | null
  mine: boolean
  status: 'pending' | 'confirmed' | 'cancelled'
  files: number
  can_manage: boolean
  can_confirm: boolean
}
type AssetOption = { id: string; name: string }
export type AssetView = {
  assets: AssetItem[]
  mode: string
  can_declare: boolean
  departments: AssetOption[]
  people: AssetOption[]
  expense_categories: AssetOption[]
  in_kind_movements: AssetOption[]
}

export async function fetchAssets(signal?: AbortSignal): Promise<AssetView> {
  const body = await getJson('/api/assets', signal)
  if (!isObject(body) || !Array.isArray(body.assets)) throw new Error('Réponse inattendue')
  return body as unknown as AssetView
}

export async function declareAsset(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/assets', body)
}

export async function changeAssetState(id: string, body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', `/api/assets/${encodeURIComponent(id)}/state`, body)
}

export async function changeAssetAssignee(
  id: string,
  body: Record<string, unknown>,
): Promise<void> {
  await sendJson('POST', `/api/assets/${encodeURIComponent(id)}/assignee`, body)
}

export async function confirmAsset(id: string): Promise<void> {
  await sendJson('POST', `/api/assets/${encodeURIComponent(id)}/confirm`, {})
}

// --- Objectifs (SPEC §6.G) ---

export type ObjectiveItem = { id: string; title: string; status: string }
export type ObjectiveEntry = {
  id: string
  title: string
  details: boolean
  rationale: string | null
  confidentiality: string
  owner: string
  departments: string[]
  status: string
  priority: string
  progress: string | null
  items: ObjectiveItem[]
  history: {
    field: string
    value: string
    reason: string | null
    item: string | null
    actor: string
    occurred_at: string
  }[]
  can_edit: boolean
}
export type ObjectiveView = {
  objectives: ObjectiveEntry[]
  can_create: boolean
  departments: { id: string; name: string }[]
  people: { id: string; name: string }[]
}

export async function fetchObjectives(signal?: AbortSignal): Promise<ObjectiveView> {
  const body = await getJson('/api/objectives', signal)
  if (!isObject(body) || !Array.isArray(body.objectives)) throw new Error('Réponse inattendue')
  return body as unknown as ObjectiveView
}

export async function createObjective(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/objectives', body)
}

export async function changeObjectiveStatus(
  id: string,
  body: Record<string, unknown>,
): Promise<void> {
  await sendJson('POST', `/api/objectives/${encodeURIComponent(id)}/status`, body)
}

export async function changeObjectivePriority(
  id: string,
  body: Record<string, unknown>,
): Promise<void> {
  await sendJson('POST', `/api/objectives/${encodeURIComponent(id)}/priority`, body)
}

export async function addObjectiveItem(id: string, body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', `/api/objectives/${encodeURIComponent(id)}/items`, body)
}

export async function changeObjectiveItemStatus(
  id: string,
  body: Record<string, unknown>,
): Promise<void> {
  await sendJson('POST', `/api/objectives/items/${encodeURIComponent(id)}/status`, body)
}

// Mode d'emploi (SPEC §4.9, #23) : sections permises, visite guidée et notice d'information.
export type GuideSection = {
  id: string
  title: string
  path: string
  theme: string
  // La réponse en une phrase, les étapes dans l'ordre, puis ce qu'il est bon de savoir.
  summary: string
  body: string[]
  tips: string[]
}
export type TourStep = { id: string; title: string; path: string; text: string }
export type Notice = {
  version: string
  provisional: boolean
  // L'essentiel, puis le texte complet.
  summary: { title: string; text: string }[]
  parts: { title: string; text: string }[]
  acknowledged: boolean
}
export type GuideView = {
  themes: { id: string; title: string }[]
  sections: GuideSection[]
  tour: TourStep[]
  notice: Notice
}

export async function fetchGuide(signal?: AbortSignal): Promise<GuideView> {
  const body = await getJson('/api/guide', signal)
  if (!isObject(body) || !Array.isArray(body.sections) || !isObject(body.notice))
    throw new Error('Réponse inattendue')
  return body as unknown as GuideView
}

export async function acknowledgeNotice(): Promise<void> {
  await sendJson('POST', '/api/guide/notice', {})
}

// Coffre-fort documentaire (SPEC §6.F).
export type VaultDocument = {
  id: string
  title: string
  category: string
  audience: { roles: string[]; departments: string[]; people: string[] } | null
  concerns: string | null
  sensitive: boolean
  confidentiality: string
  expires_on: string | null
  expiry: string
  note: string | null
  added_at: string
  previous: { id: string; added_at: string }[]
  // Tâches de lecture (#169) : mes demandes, celle qui m'attend, et le droit d'en demander.
  readings: VaultReading[]
  my_reading: VaultMyReading | null
  can_request_reading: boolean
}
export type VaultReading = {
  id: string
  kind: string
  due_on: string
  message: string | null
  requested_at: string
  people: { name: string; read_at: string | null }[]
}
export type VaultMyReading = {
  id: string
  kind: string
  due_on: string
  message: string | null
  requested_by: string
}
export type VaultOption = { id: string; name: string }
export type VaultView = {
  documents: VaultDocument[]
  can_add: boolean
  categories: string[]
  roles: string[]
  departments: VaultOption[]
  people: VaultOption[]
  suggested: Record<string, string[]>
  sensitive_by_default: string[]
  alert_days: number
}

export async function fetchVault(signal?: AbortSignal, department?: string): Promise<VaultView> {
  const body = await getJson(`/api/vault${ofDepartment(department)}`, signal)
  if (!isObject(body) || !Array.isArray(body.documents)) throw new Error('Réponse inattendue')
  return body as unknown as VaultView
}

export async function addVaultDocument(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/vault', body)
}

export async function vaultLink(id: string): Promise<string> {
  const body = await sendOnce('POST', `/api/vault/${encodeURIComponent(id)}/link`, {})
  if (!isObject(body) || typeof body.url !== 'string') throw new Error('Réponse inattendue')
  return body.url
}

export async function fetchVaultReaders(id: string): Promise<VaultOption[]> {
  const body = await getJson(`/api/vault/${encodeURIComponent(id)}/readers`)
  if (!isObject(body) || !Array.isArray(body.people)) throw new Error('Réponse inattendue')
  return body.people as VaultOption[]
}

export async function requestVaultReading(
  id: string,
  body: { kind: string; person_ids: string[]; due_on: string; message: string | null },
): Promise<void> {
  await sendJson('POST', `/api/vault/${encodeURIComponent(id)}/readings`, body)
}

export async function confirmVaultReading(requestId: string): Promise<void> {
  await sendJson('POST', `/api/vault/readings/${encodeURIComponent(requestId)}/read`, {})
}

// Partenaires (SPEC §6.I).
export type PartnerLine = {
  id: string
  name: string
  status: string
  departments: string[]
  referent: string
  updated_at: string
}
export type PartnerList = {
  partners: PartnerLine[]
  can_create: boolean
  departments: VaultOption[]
  people: VaultOption[]
}
export type PartnerDetail = {
  id: string
  name: string
  contact: string | null
  reason: string
  status: string
  departments: string[]
  referent: string
  history: { status: string; reason: string; by: string | null; at: string }[]
  comments: { author: string; body: string; at: string }[]
  next_statuses: string[]
  can_send_for_signature: boolean
  signature_requests: number
}

export async function fetchPartners(signal?: AbortSignal): Promise<PartnerList> {
  const body = await getJson('/api/partners', signal)
  if (!isObject(body) || !Array.isArray(body.partners)) throw new Error('Réponse inattendue')
  return body as unknown as PartnerList
}

export async function fetchPartner(id: string): Promise<PartnerDetail> {
  const body = await getJson(`/api/partners/${encodeURIComponent(id)}`)
  if (!isObject(body) || typeof body.name !== 'string') throw new Error('Réponse inattendue')
  return body as unknown as PartnerDetail
}

export async function createPartner(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/partners', body)
}

export async function movePartner(id: string, status: string, reason: string): Promise<void> {
  await sendJson('POST', `/api/partners/${encodeURIComponent(id)}/status`, { status, reason })
}

export async function commentPartner(id: string, text: string): Promise<void> {
  await sendJson('POST', `/api/partners/${encodeURIComponent(id)}/comments`, { body: text })
}

// Circuits de validation réglables (porteur, 18/11/2026).
export type CircuitStep = { pools: string[]; count: number; above_threshold: boolean }
export type CircuitItem = {
  circuit: string
  steps: CircuitStep[]
  pools: string[]
  is_default: boolean
  has_threshold: boolean
}
export type CircuitList = {
  circuits: CircuitItem[]
  pools: string[]
  max_count: number
  max_steps: number
}

export async function fetchCircuits(signal?: AbortSignal): Promise<CircuitList> {
  const body = await getJson('/api/settings/circuits', signal)
  if (!isObject(body) || !Array.isArray(body.circuits)) throw new Error('Réponse inattendue')
  return body as unknown as CircuitList
}

export async function changeCircuit(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/settings/circuits', body)
}

// Signature électronique (SPEC §6.H).
export type FieldKind =
  | 'signature'
  | 'text'
  | 'date'
  | 'checkbox'
  | 'mention'
  | 'address'
  | 'number'
  | 'amount'
  | 'phone'
  | 'id_number'
  | 'full_name'
  | 'email'
  | 'signing_date'
export type FieldPlace = { page: number; x: number; y: number; width: number; height: number }
export type SignatureField = {
  id: string
  label: string
  kind: FieldKind
  required: boolean
  expected: string | null
  /** Où il est posé, en fractions de la page vue (haut à gauche) ; absent : à remplir à part. */
  place?: FieldPlace | null
}
export type SignatureSigner = {
  name: string
  external: boolean
  status: string
  signed_at: string | null
}
export type SignatureRequestItem = {
  id: string
  title: string
  message: string | null
  status: string
  sealed: boolean
  sender: string
  created_at: string
  expires_at: string
  sequential: boolean
  document_sha256: string
  signers: SignatureSigner[]
  my_status: string | null
  my_fields: SignatureField[]
  can_sign: boolean
  can_cancel: boolean
  consent: string
  verification_code: string | null
}
export type SignatureList = {
  sent: SignatureRequestItem[]
  to_sign: SignatureRequestItem[]
  can_send: boolean
}
export type ExternalSignature = {
  title: string
  message: string | null
  sender: string
  signer: string
  status: string
  my_status: string
  document_sha256: string
  consent: string
  fields: SignatureField[]
}
export type SignatureVerification = {
  title: string
  status: string
  sealed: boolean
  signed_document_sha256: string | null
  signers: SignatureSigner[]
}

export async function fetchSignatures(signal?: AbortSignal): Promise<SignatureList> {
  const body = await getJson('/api/signatures', signal)
  if (!isObject(body) || !Array.isArray(body.sent)) throw new Error('Réponse inattendue')
  return body as unknown as SignatureList
}

export async function sendSignatureRequest(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/signatures', body)
}

export async function signatureAction(
  id: string,
  action: 'sign' | 'decline' | 'cancel' | 'document' | 'result',
  body: Record<string, unknown> = {},
): Promise<unknown> {
  return sendJson('POST', `/api/signatures/${encodeURIComponent(id)}/${action}`, body)
}

/** Version PDF d'un fichier déjà envoyé (Word, Excel, photo) ; un PDF revient tel quel. */
export async function prepareForSignature(fileId: string): Promise<StoredFile> {
  const path = `/api/signatures/prepare/${encodeURIComponent(fileId)}`
  return (await sendJson('POST', path, {})) as StoredFile
}

/** Octets d'un document servi par Jini (lien à usage unique ou lien personnel). */
export async function fetchBytes(url: string): Promise<ArrayBuffer> {
  if (!url.startsWith('/api/')) throw new Error('Adresse inattendue')
  const response = await call(url, { credentials: 'same-origin' })
  if (!response.ok) throw new ApiError(response.status, null)
  return response.arrayBuffer()
}

// Pages publiques (signataire externe, vérification) : sans session ni jeton CSRF.
async function publicJson(method: 'GET' | 'POST', path: string, body?: unknown): Promise<unknown> {
  const response = await call(path, {
    method,
    credentials: 'omit',
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = isObject(payload) ? payload.detail : null
    const code = isObject(detail) && typeof detail.code === 'string' ? detail.code : null
    throw new ApiError(response.status, code)
  }
  return payload
}

export async function fetchExternalSignature(token: string): Promise<ExternalSignature> {
  return (await publicJson('GET', `/api/sign/${encodeURIComponent(token)}`)) as ExternalSignature
}

export async function externalSignatureAction(
  token: string,
  action: 'code' | 'sign' | 'decline',
  body?: Record<string, unknown>,
): Promise<{ status: string }> {
  return (await publicJson(
    'POST',
    `/api/sign/${encodeURIComponent(token)}/${action}`,
    body ?? {},
  )) as { status: string }
}

export async function verifySignature(code: string): Promise<SignatureVerification> {
  return (await publicJson(
    'GET',
    `/api/verify/${encodeURIComponent(code)}`,
  )) as SignatureVerification
}

// --- Modèles de documents (SPEC §6.H, ADR-0048) ---

export type TemplateField = {
  name: string
  label: string
  kind: 'text' | 'date' | 'amount' | 'long'
}
export type TemplateItem = {
  code: string
  name: string
  help: string
  version: number
  status: 'provisional' | 'validated'
  payslip: boolean
  // Acte rempli depuis un registre : une cession, ou une décision.
  source?: 'share_transfer' | 'decision' | null
  fields: TemplateField[]
  updated_at: string | null
}
export type TemplateList = {
  templates: TemplateItem[]
  can_validate: boolean
  representative: string | null
  people: { user_id: string; name: string; department: string | null }[]
}

export async function fetchTemplates(signal?: AbortSignal): Promise<TemplateList> {
  const body = await getJson('/api/templates', signal)
  if (!isObject(body) || !Array.isArray(body.templates)) throw new Error('Réponse inattendue')
  return body as unknown as TemplateList
}

export function templateFileUrl(code: string): string {
  return `/api/templates/${encodeURIComponent(code)}/file`
}

export async function addTemplate(body: Record<string, unknown>): Promise<void> {
  await sendJson('POST', '/api/templates', body)
}

export async function validateTemplate(
  code: string,
  version: number,
  rationale: string,
): Promise<void> {
  const path = `/api/templates/${encodeURIComponent(code)}/validate`
  await sendJson('POST', path, { version, rationale })
}

export async function createFromTemplate(
  code: string,
  title: string,
  values: Record<string, string>,
): Promise<StoredFile> {
  const path = `/api/templates/${encodeURIComponent(code)}/documents`
  return (await sendJson('POST', path, { title, values })) as StoredFile
}

// --- Paie (SPEC §6.J, ADR-0048) ---

export type PayrollItemKind = 'bonus' | 'overtime' | 'absence' | 'leave' | 'advance'
export type PayslipItem = {
  id: string
  period: string
  source: 'uploaded' | 'generated'
  rectification: boolean
  rationale: string | null
  created_at: string
}
export type PayrollEmployee = {
  user_id: string
  name: string
  department: string | null
  contract: {
    job_title: string
    department_id: string | null
    contract_type: string
    hired_on: string
    ended_on: string | null
    base_salary_xaf: string
  } | null
  items: {
    id: string
    kind: PayrollItemKind
    unit: 'xaf' | 'hours' | 'days'
    quantity: string
    rationale: string
  }[]
  payslips: PayslipItem[]
}
export type PayrollView = {
  period: string
  employees: PayrollEmployee[]
  departments: { id: string; name: string }[]
  totals: { gross_xaf: string; net_xaf: string; payslips: number }
}
export type PayrollPreview = {
  rows: {
    line: number
    name: string
    gross: string | null
    deductions: string | null
    net: string | null
    lines: { label: string; amount: string }[]
    rectifies: boolean
    problems: string[]
  }[]
  problem: string | null
  absent: string[]
  ready: boolean
}

export async function fetchPayroll(period: string, signal?: AbortSignal): Promise<PayrollView> {
  const body = await getJson(`/api/payroll?period=${encodeURIComponent(period)}`, signal)
  if (!isObject(body) || !Array.isArray(body.employees)) throw new Error('Réponse inattendue')
  return body as unknown as PayrollView
}

// Dépôt groupé des fiches de paie (#170) : Jini propose la personne d'après le nom du fichier,
// la finance confirme, tout part ensemble.
export type PayslipMatch = { filename: string; user_id: string | null }

export async function matchPayslips(filenames: string[]): Promise<PayslipMatch[]> {
  const body = await sendJson('POST', '/api/payroll/payslips/match', { filenames })
  if (!isObject(body) || !Array.isArray(body.lines)) throw new Error('Réponse inattendue')
  return body.lines as PayslipMatch[]
}

export async function depositPayslips(
  period: string,
  lines: { user_id: string; file_id: string; rationale?: string }[],
): Promise<number> {
  const body = await sendJson('POST', '/api/payroll/payslips/batch', { period, lines })
  if (!isObject(body) || typeof body.payslips !== 'number') throw new Error('Réponse inattendue')
  return body.payslips
}

/** Envoi d'un fichier qui attend son tour : la limite d'envoi (30 par minute) s'applique à
 * tout le monde ; au-delà, Jini patiente puis reprend, sans rien perdre. */
export async function uploadPatiently(file: File, attempts = 3): Promise<StoredFile> {
  for (let attempt = 1; ; attempt += 1) {
    try {
      return await uploadFile(file)
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 429 || attempt >= attempts) throw error
      await new Promise((resolve) => setTimeout(resolve, 30_000))
    }
  }
}

// Masse salariale (SPEC §3.3) : totaux par pôle, jamais une personne.
export type PayrollMassGroup = {
  department_id: string | null
  name: string
  headcount: number
  total_xaf: string
  budget_xaf: string | null
}
export type PayrollMass = {
  period: string
  headcount: number
  total_xaf: string | null
  groups: PayrollMassGroup[]
}

export async function fetchPayrollMass(period: string, signal?: AbortSignal): Promise<PayrollMass> {
  const body = await getJson(`/api/payroll/mass?period=${encodeURIComponent(period)}`, signal)
  if (!isObject(body) || !Array.isArray(body.groups)) throw new Error('Réponse inattendue')
  return body as unknown as PayrollMass
}

export async function payrollAction(
  action: 'contracts' | 'items' | 'payslips' | 'import/commit',
  body: Record<string, unknown>,
): Promise<void> {
  await sendJson('POST', `/api/payroll/${action}`, body)
}

export async function cancelPayrollItem(id: string, rationale: string): Promise<void> {
  await sendJson('POST', `/api/payroll/items/${encodeURIComponent(id)}/cancel`, { rationale })
}

export async function previewPayroll(period: string, fileId: string): Promise<PayrollPreview> {
  const body = await sendJson('POST', '/api/payroll/import/preview', { period, file_id: fileId })
  if (!isObject(body) || !Array.isArray(body.rows)) throw new Error('Réponse inattendue')
  return body as unknown as PayrollPreview
}

export async function exportPayroll(period: string): Promise<Blob> {
  const response = await post('/api/payroll/export', { period })
  if (!response.ok) throw await refusal(response)
  return response.blob()
}

export async function fetchMyPayslips(signal?: AbortSignal): Promise<PayslipItem[]> {
  const body = await getJson('/api/payslips', signal)
  if (!isObject(body) || !Array.isArray(body.payslips)) throw new Error('Réponse inattendue')
  return body.payslips as PayslipItem[]
}

export async function payslipLink(id: string): Promise<string> {
  const body = await sendOnce('POST', `/api/payslips/${encodeURIComponent(id)}/link`, {})
  if (!isObject(body) || typeof body.url !== 'string' || !body.url.startsWith('/api/payslips/'))
    throw new Error('Réponse inattendue')
  return body.url
}

/** Acte rempli avec ce que contient le registre du capital ou des décisions. */
export async function createFromRegister(code: string, sourceId: string): Promise<StoredFile> {
  const path = `/api/templates/${encodeURIComponent(code)}/from-register`
  return (await sendJson('POST', path, { source_id: sourceId })) as StoredFile
}

// --- Inscription par lien (SPEC §3.4, #19) ---

export type PendingPerson = {
  user_id: string
  name: string
  purpose: string | null
  signed_up_at: string
}

export async function createSignupLink(
  purpose: string,
  note: string,
): Promise<{ url: string; expires_at: string }> {
  return (await sendJson('POST', '/api/people/signup-links', {
    purpose,
    note: note.trim() || null,
  })) as { url: string; expires_at: string }
}

export async function fetchPendingPeople(signal?: AbortSignal): Promise<PendingPerson[]> {
  const body = await getJson('/api/people/pending', signal)
  if (!isObject(body) || !Array.isArray(body.people)) throw new Error('Réponse inattendue')
  return body.people as PendingPerson[]
}

export async function registerEmployee(
  body: Record<string, unknown>,
): Promise<{ invited: boolean }> {
  return (await sendJson('POST', '/api/people/employees', body)) as { invited: boolean }
}

// --- Administrateur technique (ADR-0062) ---

export type TechnicalAccount = {
  user_id: string
  name: string
  status: string
  last_login_at: string | null
  passkey_count: number | null
  invitation_pending: boolean
  /** Pôle d'un employé sans pouvoir, le seul qu'il puisse déplacer. */
  movable_from: string | null
}
export type AccountsView = {
  accounts: TechnicalAccount[]
  departments: { id: string; name: string }[]
}
export type KeptTeam = {
  id: string
  name: string
  closed: boolean
  members: { id: string; owner: boolean }[]
}
export type KeptTeams = { teams: KeptTeam[]; people: { id: string; name: string }[] }

export async function fetchAccounts(signal?: AbortSignal): Promise<AccountsView> {
  return (await getJson('/api/people/accounts', signal)) as AccountsView
}

export async function resendInvitation(userId: string): Promise<void> {
  await sendJson('POST', `/api/people/${encodeURIComponent(userId)}/invitation`, {})
}

export async function moveEmployee(userId: string, department: string): Promise<void> {
  const path = `/api/people/${encodeURIComponent(userId)}/department`
  await sendJson('POST', path, { department_id: department })
}

const KEPT_TEAMS = '/api/messaging/administration/teams'

export async function fetchKeptTeams(signal?: AbortSignal): Promise<KeptTeams> {
  return (await getJson(KEPT_TEAMS, signal)) as KeptTeams
}

export async function openKeptTeam(name: string, owner: string): Promise<void> {
  await sendJson('POST', KEPT_TEAMS, { name, owner_id: owner })
}

export async function changeKeptTeam(
  team: string,
  what: 'name' | 'closed' | 'members' | 'members/remove' | 'owners',
  body: Record<string, unknown>,
): Promise<void> {
  await sendJson('POST', `${KEPT_TEAMS}/${encodeURIComponent(team)}/${what}`, body)
}

// Page publique : ni cookie, ni jeton de session.
async function signupRequest(token: string, options: RequestInit = {}): Promise<unknown> {
  const response = await call(`/api/signup/${encodeURIComponent(token)}`, {
    ...options,
    credentials: 'omit',
  })
  const payload: unknown = await response.json().catch(() => null)
  if (response.ok) return payload
  const detail = isObject(payload) ? payload.detail : null
  const code = isObject(detail) && typeof detail.code === 'string' ? detail.code : null
  throw new ApiError(response.status, code)
}

export async function fetchSignup(token: string): Promise<{ purpose: string }> {
  return (await signupRequest(token)) as { purpose: string }
}

export async function submitSignup(token: string, body: Record<string, string>): Promise<void> {
  await signupRequest(token, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

// Déblocage d'une personne qui a perdu tous ses facteurs (ADR-0052, porteur 22/12/2026).
export type FactorReset = {
  id: string
  person_name: string
  reason: string
  method: 'in_person' | 'video'
  done_by_name: string
  done_at: string
  recovery_sent: boolean
}
export type FactorResetList = { resets: FactorReset[]; people: { id: string; name: string }[] }

export async function fetchFactorResets(signal?: AbortSignal): Promise<FactorResetList> {
  const body = await getJson('/api/factor-resets', signal)
  if (!isObject(body) || !Array.isArray(body.resets) || !Array.isArray(body.people))
    throw new Error('Réponse inattendue')
  return body as unknown as FactorResetList
}

export async function resetFactors(
  personId: string,
  reason: string,
  method: string,
): Promise<void> {
  await sendJson('POST', '/api/factor-resets', { person_id: personId, reason, method })
}
