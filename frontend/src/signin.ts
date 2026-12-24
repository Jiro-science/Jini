// Se reconnecter sans perdre ce qu'on faisait (ADR-0062). La connexion se fait chez Zitadel, dans une
// petite fenêtre ; Jini n'y voit ni mot de passe ni passkey. Au retour, la page qui attendait demande
// elle-même au serveur qui est connecté : elle ne croit aucun message.

const POPUP = 'jini:reconnexion'
const BACK = 'jini:retour'
const PATH = '/reconnexion'

/** Application installée sur un iPhone : une fenêtre y aurait une autre session. */
const alone = () => (navigator as { standalone?: boolean }).standalone === true

/** Ouvre la connexion dans une petite fenêtre. `false` : on quitte la page, et on y reviendra. */
export function openSignIn(): boolean {
  const popup = alone() ? null : window.open(PATH, 'jini-reconnexion', 'popup,width=480,height=720')
  if (popup) return true
  leaveToSignIn()
  return false
}

/** Connexion à la place de la page, puis retour au même endroit. */
export function leaveToSignIn(): void {
  sessionStorage.setItem(BACK, location.pathname + location.search)
  location.assign('/api/auth/login')
}

/** Au chargement : la petite fenêtre fait son aller-retour, une page quittée se retrouve. */
export function arrive(): 'page' | 'leaving' | 'done' {
  if (location.pathname === PATH) {
    sessionStorage.setItem(POPUP, '1')
    location.replace('/api/auth/login')
    return 'leaving'
  }
  if (location.pathname !== '/') return 'page'
  if (sessionStorage.getItem(POPUP)) {
    sessionStorage.removeItem(POPUP)
    window.close()
    return 'done'
  }
  const back = sessionStorage.getItem(BACK)
  sessionStorage.removeItem(BACK)
  if (back) history.replaceState(null, '', back)
  return 'page'
}
