// Un document créé depuis un modèle passe à la page suivante (signature, coffre-fort) par
// l'ancre de l'adresse, jamais envoyée au serveur. Il ne sert qu'une fois : l'ancre est retirée.

export type ReadyDocument = { id: string; title: string; signers?: string[] }

const UUID = /^[0-9a-f-]{36}$/

export function readyDocumentHref(path: string, document: ReadyDocument): string {
  const given = new URLSearchParams({ document: document.id, title: document.title })
  if (document.signers?.length) given.set('signers', document.signers.join(','))
  return `${path}#${given}`
}

export function takeReadyDocument(): ReadyDocument | null {
  const given = new URLSearchParams(window.location.hash.slice(1))
  const id = given.get('document')
  if (!id || !UUID.test(id)) return null
  // Après le premier rendu : React peut appeler deux fois l'initialisation en développement.
  setTimeout(() => window.history.replaceState(null, '', window.location.pathname))
  return {
    id,
    title: (given.get('title') ?? '').slice(0, 160),
    signers: (given.get('signers') ?? '').split(',').filter((s) => UUID.test(s)),
  }
}
