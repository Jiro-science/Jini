import { useState } from 'react'

import Icon from '../components/Icon'
import { sendMessage, type CardKind } from './api'
import SendTo from './SendTo'

/** Partager une fiche dans une conversation : une carte, qui ne donne aucun droit (RG-40). */
export default function ShareButton({ kind, id }: { kind: CardKind; id: string }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button
        type="button"
        className="share-button"
        onClick={() => setOpen(true)}
        data-testid="share"
      >
        <Icon name="messages" />
        Partager dans la messagerie
      </button>
      {open && (
        <SendTo
          title="Partager"
          withText
          onSend={(conversation, text) =>
            sendMessage(conversation, { body: text, card: { kind, id } })
          }
          onClose={() => setOpen(false)}
        >
          <p className="discreet">
            Seules les personnes qui voient déjà cet élément dans Jini en verront le contenu.
          </p>
        </SendTo>
      )}
    </>
  )
}
