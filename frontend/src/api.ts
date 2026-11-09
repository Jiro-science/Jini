// Appels à l'API de Jini (même origine). La session est un cookie HttpOnly : aucun jeton n'est
// jamais manipulé par le frontend, sauf le jeton CSRF de la session, joint aux requêtes
// modifiantes dans l'en-tête X-CSRF-Token.

export type MonCompte = {
  connected_at: string
  session_expires_at: string
  previous_login_at: string | null
}

export class NonConnecte extends Error {}

function estObjet(valeur: unknown): valeur is Record<string, unknown> {
  return typeof valeur === 'object' && valeur !== null
}

export async function lireMonCompte(signal?: AbortSignal): Promise<MonCompte> {
  const reponse = await fetch('/api/me', { signal, credentials: 'same-origin' })
  if (reponse.status === 401) throw new NonConnecte()
  if (!reponse.ok) throw new Error('Réponse inattendue')
  const corps: unknown = await reponse.json()
  if (
    !estObjet(corps) ||
    typeof corps.connected_at !== 'string' ||
    typeof corps.session_expires_at !== 'string' ||
    !(corps.previous_login_at === null || typeof corps.previous_login_at === 'string')
  ) {
    throw new Error('Réponse inattendue')
  }
  return {
    connected_at: corps.connected_at,
    session_expires_at: corps.session_expires_at,
    previous_login_at: corps.previous_login_at,
  }
}

async function jetonCsrf(): Promise<string> {
  const reponse = await fetch('/api/auth/session', { credentials: 'same-origin' })
  if (reponse.status === 401) throw new NonConnecte()
  const corps: unknown = await reponse.json()
  if (!estObjet(corps) || typeof corps.csrf_token !== 'string') {
    throw new Error('Réponse inattendue')
  }
  return corps.csrf_token
}

/** Ferme la session Jini, puis renvoie l'adresse de déconnexion de Zitadel. */
export async function seDeconnecter(): Promise<string> {
  const reponse = await fetch('/api/auth/logout', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'X-CSRF-Token': await jetonCsrf() },
  })
  if (!reponse.ok) throw new Error('Déconnexion impossible')
  const corps: unknown = await reponse.json()
  if (!estObjet(corps) || typeof corps.logout_url !== 'string') {
    throw new Error('Réponse inattendue')
  }
  return corps.logout_url
}
