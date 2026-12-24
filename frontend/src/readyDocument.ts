// Un document créé depuis un modèle passe à la page suivante (signature, coffre-fort) par
// l'ancre de l'adresse, jamais envoyée au serveur. Il ne sert qu'une fois : l'ancre est retirée.

import { useEffect, useState } from 'react'

export type ReadyDocument = { id: string; title: string; signers?: string[] }

const UUID = /^[0-9a-f-]{36}$/

export function readyDocumentHref(path: string, document: ReadyDocument): string {
  const given = new URLSearchParams({ document: document.id, title: document.title })
  if (document.signers?.length) given.set('signers', document.signers.join(','))
  return `${path}#${given}`
}

/** Le document reçu. L'ancre s'efface une fois la page affichée, jamais pendant sa préparation :
 * React peut recommencer celle-ci. */
export function useReadyDocument(): ReadyDocument | null {
  const [ready] = useState(readyDocument)
  useEffect(() => {
    if (ready) window.history.replaceState(null, '', window.location.pathname)
  }, [ready])
  return ready
}

function readyDocument(): ReadyDocument | null {
  const given = new URLSearchParams(window.location.hash.slice(1))
  const id = given.get('document')
  if (!id || !UUID.test(id)) return null
  return {
    id,
    title: (given.get('title') ?? '').slice(0, 160),
    signers: (given.get('signers') ?? '').split(',').filter((s) => UUID.test(s)),
  }
}
