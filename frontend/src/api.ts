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
