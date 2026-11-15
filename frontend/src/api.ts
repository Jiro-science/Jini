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
  const body: unknown = await response.json()
  if (
    !isObject(body) ||
    typeof body.connected_at !== 'string' ||
    typeof body.session_expires_at !== 'string' ||
    !(body.previous_login_at === null || typeof body.previous_login_at === 'string') ||
    !isStringList(body.functions) ||
    !isStringList(body.capacities) ||
    !isStringList(body.permissions) ||
    typeof body.passkey_required !== 'boolean'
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
