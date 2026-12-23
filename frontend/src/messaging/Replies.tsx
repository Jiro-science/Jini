import { useEffect, useRef, type ReactNode } from 'react'

import Icon from '../components/Icon'
import type { Message } from './api'

/** Réponses d'une publication, sous elle et dans le même cadre : repliables, avec une case pour
 * répondre. */
export default function Replies({
  post,
  replies,
  folded,
  canAct,
  answering,
  composer,
  onFold,
  onAll,
  onRead,
  onAnswer,
  children,
}: {
  post: Message
  /** Les réponses déjà là, de la plus ancienne à la plus récente. */
  replies: Message[]
  folded: boolean
  canAct: boolean
  answering: boolean
  composer: ReactNode
  onFold: (folded: boolean) => void
  /** Charge toutes les réponses. */
  onAll: () => void
  /** La dernière réponse est sous les yeux. */
  onRead: (seq: number) => void
  onAnswer: () => void
  children: ReactNode
}) {
  const end = useRef<HTMLSpanElement>(null)
  const count = post.thread?.replies ?? 0
  const unread = post.thread?.unread ?? 0
  const missing = count - replies.filter((r) => !r.deleted).length
  const last = replies.at(-1)?.seq
  const seen = useRef({ onAll, onRead })
  useEffect(() => {
    seen.current = { onAll, onRead }
  })

  // Lu : la fin des réponses est à l'écran, et aucune nouvelle n'est restée cachée.
  useEffect(() => {
    const mark = end.current
    if (!mark || folded || unread === 0 || last === undefined) return
    const shown = replies.filter((r) => !r.deleted).length
    const watch = new IntersectionObserver((entries) => {
      if (document.hidden || !entries.some((e) => e.isIntersecting)) return
      watch.disconnect()
      if (missing > 0 && unread > shown) seen.current.onAll()
      else seen.current.onRead(last)
    })
    watch.observe(mark)
    return () => watch.disconnect()
  }, [folded, unread, last, missing, replies])

  if (count === 0 && replies.length === 0 && !canAct) return null
  return (
    <div className="replies" data-testid="replies">
      {count > 0 && (
        <button
          type="button"
          className="replies-toggle"
          aria-expanded={!folded}
          onClick={() => onFold(!folded)}
          data-testid="replies-toggle"
        >
          <Icon name="thread" />
          {count} {count > 1 ? 'réponses' : 'réponse'} · {folded ? 'Afficher' : 'Masquer'}
          {unread > 0 && (
            <span className="count">
              {unread}
              <span className="sr-only"> non lues</span>
            </span>
          )}
        </button>
      )}
      {!folded && (
        <div className="replies-open">
          {missing > 0 && (
            <button
              type="button"
              className="replies-more"
              onClick={onAll}
              data-testid="replies-more"
            >
              {missing > 1 ? `Voir les ${missing} autres réponses` : "Voir l'autre réponse"}
            </button>
          )}
          <ol>{children}</ol>
          <span ref={end} aria-hidden />
        </div>
      )}
      {canAct &&
        (answering ? (
          composer
        ) : (
          <button type="button" className="replies-answer" onClick={onAnswer} data-testid="answer">
            Répondre à ce message
          </button>
        ))}
    </div>
  )
}
