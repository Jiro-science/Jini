import { forget } from './memory'

// Un seul compte à la fois dans le navigateur : si un autre onglet se déconnecte ou change de compte,
// celui-ci se recharge, pour ne rien laisser à l'écran de la personne d'avant.

const channel = 'BroadcastChannel' in window ? new BroadcastChannel('jini-session') : null
let user: string | null = null

function restart() {
  forget()
  user = null
  window.location.reload()
}

channel?.addEventListener('message', (event: MessageEvent<string | null>) => {
  if (user !== null && event.data !== user) restart()
})

// « Retour » après la déconnexion : le navigateur peut remontrer la page telle qu'elle était.
window.addEventListener('pageshow', (event) => {
  if (event.persisted) restart()
})

/** Le serveur vient de dire qui est connecté. */
export function enterAccount(id: string): void {
  if (user !== null && user !== id) return restart()
  user = id
  channel?.postMessage(id)
}

export function leaveAccount(): void {
  forget()
  user = null
  channel?.postMessage(null)
}
