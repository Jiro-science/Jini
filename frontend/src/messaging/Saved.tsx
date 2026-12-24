import { useEffect, useState } from 'react'

import Dialog from '../components/Dialog'
import { fetchSaved, saveMessage, type Hit } from './api'
import { formatWhen } from './dates'
import { withoutMarks } from './markup'
import Waiting from '../components/Waiting'

/** Messages gardés pour plus tard : pour soi seul. */
export default function Saved({
  nameOf,
  titleOf,
  onOpen,
  onClose,
}: {
  nameOf: (id: string) => string
  titleOf: (conversation: string) => string
  onOpen: (hit: Hit) => void
  onClose: () => void
}) {
  const [hits, setHits] = useState<Hit[] | null>(null)
  const [failure, setFailure] = useState(false)

  useEffect(() => {
    fetchSaved().then(
      ({ messages }) => setHits(messages),
      () => setFailure(true),
    )
  }, [])

  function letGo(hit: Hit) {
    setFailure(false)
    saveMessage(hit.message_id, false).then(
      () => setHits((before) => before?.filter((h) => h !== hit) ?? null),
      () => setFailure(true),
    )
  }

  return (
    <Dialog label="Messages enregistrés" variant="panel" onClose={onClose} testId="saved">
      <div className="sheet">
        <div className="sheet-body">
          <h2>Messages enregistrés</h2>
          <p className="discreet">Personne d'autre ne voit cette liste.</p>
          {failure && (
            <p className="notice" role="alert">
              Ce n'est pas passé. Réessayez dans un instant.
            </p>
          )}
          {!hits && !failure && <Waiting />}
          {hits?.length === 0 && (
            <p>Rien pour l'instant. Les actions d'un message permettent de le garder ici.</p>
          )}
          <ul className="saved-list">
            {hits?.map((hit) => (
              <li key={hit.message_id} data-testid="saved-message">
                <button type="button" onClick={() => onOpen(hit)}>
                  <strong>{nameOf(hit.author_id)}</strong>{' '}
                  <small>
                    {titleOf(hit.conversation_id)}, {formatWhen(hit.at)}
                  </small>
                  {hit.title && <b>{hit.title}</b>}
                  <span>{withoutMarks(hit.excerpt)}</span>
                </button>
                <button type="button" onClick={() => letGo(hit)} data-testid="saved-remove">
                  Retirer
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Dialog>
  )
}
