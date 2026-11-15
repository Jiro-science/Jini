// Appels à l'API de Jini (même origine). La session est un cookie HttpOnly : aucun jeton n'est
// jamais manipulé par le frontend, sauf le jeton CSRF de la session, joint aux requêtes
// modifiantes dans l'en-tête X-CSRF-Token.

export type Account = {
  connected_at: string
  session_expires_at: string
  previous_login_at: string | null
  functions: string[]
  capacities: string[]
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

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

export async function fetchAccount(signal?: AbortSignal): Promise<Account> {
  const response = await fetch('/api/me', { signal, credentials: 'same-origin' })
  if (response.status === 401) throw new NotSignedInError()
  if (!response.ok) throw new Error('Réponse inattendue')
  return asAccount(await response.json())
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
    connected_at: body.connected_at,
    session_expires_at: body.session_expires_at,
    previous_login_at: body.previous_login_at,
    functions: body.functions,
    capacities: body.capacities,
    permissions: body.permissions,
    passkey_required: body.passkey_required,
    passkey_count: body.passkey_count,
    second_passkey_required: body.second_passkey_required,
    bootstrap_review_pending: body.bootstrap_review_pending,
  }
}

async function fetchCsrfToken(): Promise<string> {
  const response = await fetch('/api/auth/session', { credentials: 'same-origin' })
  if (response.status === 401) throw new NotSignedInError()
  const body: unknown = await response.json()
  if (!isObject(body) || typeof body.csrf_token !== 'string') {
    throw new Error('Réponse inattendue')
  }
  return body.csrf_token
}

/** Ferme la session Jini, puis renvoie l'adresse de déconnexion de Zitadel. */
export async function signOut(): Promise<string> {
  const response = await fetch('/api/auth/logout', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'X-CSRF-Token': await fetchCsrfToken() },
  })
  if (!response.ok) throw new Error('Déconnexion impossible')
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
}

/** Erreur de l'API avec son code stable (ex. « department_name_taken »), jamais son message. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string | null

  constructor(status: number, code: string | null) {
    super(`API ${status}`)
    this.status = status
    this.code = code
  }
}

async function getJson(path: string, signal?: AbortSignal): Promise<unknown> {
  const response = await fetch(path, { signal, credentials: 'same-origin' })
  if (response.status === 401) throw new NotSignedInError()
  if (!response.ok) throw new ApiError(response.status, null)
  return response.json()
}

async function sendJson(method: 'POST' | 'PATCH', path: string, body: unknown): Promise<unknown> {
  const response = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': await fetchCsrfToken() },
    body: JSON.stringify(body),
  })
  if (response.status === 401) throw new NotSignedInError()
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = isObject(payload) ? payload.detail : null
    const code = isObject(detail) && typeof detail.code === 'string' ? detail.code : null
    throw new ApiError(response.status, code)
  }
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
  const response = await fetch('/api/bootstrap/review', { signal, credentials: 'same-origin' })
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
export async function uploadFile(file: File): Promise<StoredFile> {
  const response = await fetch('/api/files', {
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
  const body = await sendJson('POST', `/api/files/${encodeURIComponent(id)}/link`, {})
  if (!isObject(body) || typeof body.url !== 'string' || !body.url.startsWith('/api/files/'))
    throw new Error('Réponse inattendue')
  return body.url
}
