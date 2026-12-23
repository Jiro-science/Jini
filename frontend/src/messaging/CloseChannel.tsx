import { useState } from 'react'

import { closeChannel } from './api'

/** Fermer ou rouvrir un canal : lecture seule, rien n'est effacé. */
export default function CloseChannel({
  channel,
  name,
  closed,
  restricted,
  run,
}: {
  channel: string
  name: string
  closed: boolean
  /** Canal privé : seuls ses membres le lisent. */
  restricted: boolean
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [sure, setSure] = useState(false)
  if (closed)
    return (
      <button
        type="button"
        onClick={() => void run(() => closeChannel(channel, false))}
        data-testid="channel-reopen"
      >
        Rouvrir
        <span className="sr-only"> le canal {name}</span>
      </button>
    )
  if (!sure)
    return (
      <button type="button" onClick={() => setSure(true)} data-testid="channel-close">
        Fermer
        <span className="sr-only"> le canal {name}</span>
      </button>
    )
  return (
    <span className="sure">
      <span>
        {restricted
          ? 'Ses membres pourront encore le lire, plus y écrire.'
          : 'Tout le monde pourra encore le lire, plus y écrire.'}
      </span>
      <button type="button" className="button secondary" onClick={() => setSure(false)}>
        Garder ouvert
      </button>
      <button
        type="button"
        className="button danger"
        onClick={() =>
          void run(() => closeChannel(channel, true)).then((ok) => ok && setSure(false))
        }
        data-testid="channel-close-confirm"
      >
        Fermer le canal
      </button>
    </span>
  )
}
