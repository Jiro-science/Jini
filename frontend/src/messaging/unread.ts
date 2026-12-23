// Ce que je viens de lire (ou de remettre en « non lu ») change le nombre du menu : le serveur
// ne l'annonce pas pour un canal. Prévient cette page et mes autres onglets ; rien n'y circule.

const NAME = 'jini-unread'
const out = new BroadcastChannel(NAME)

/** À appeler une fois l'enregistrement fait. */
export async function thenRecount<T>(saved: Promise<T>): Promise<T> {
  const result = await saved
  out.postMessage(null)
  return result
}

export function onRecount(listener: () => void): () => void {
  const incoming = new BroadcastChannel(NAME)
  incoming.onmessage = listener
  return () => incoming.close()
}
