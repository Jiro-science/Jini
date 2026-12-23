import { useEffect, useRef, type ReactNode } from 'react'

import Icon from '../components/Icon'
import type { Contact, Message } from './api'
import { summary } from './mentions'
import { Face } from './people'

/** Réponses à un message d'un canal : repliées, une ligne en donne l'aperçu ; dépliées, elles
 * s'affichent sur place, en retrait, avec une case pour répondre. */
export default function Replies({
  post,
  replies,
  open,
  people,
  nameOf,
  composer,
  onToggle,
  onAll,
  onRead,
  children,
}: {
  post: Message
  /** Les réponses déjà là, de la plus ancienne à la plus récente. */
  replies: Message[]
  open: boolean
  people: ReadonlyMap<string, Contact>
  nameOf: (id: string) => string
  /** Case de réponse ; rien pour qui ne peut pas écrire. */
  composer: ReactNode
  onToggle: () => void
  /** Charge toutes les réponses. */
  onAll: () => void
  /** La dernière réponse est sous les yeux. */
  onRead: (seq: number) => void
  children: ReactNode
}) {
  const end = useRef<HTMLSpanElement>(null)
  const count = post.thread?.replies ?? 0
  const unread = post.thread?.unread ?? 0
  const alive = replies.filter((r) => !r.deleted)
  const missing = count - alive.length
  const last = replies.at(-1)?.seq
  const seen = useRef({ onAll, onRead })
  useEffect(() => {
    seen.current = { onAll, onRead }
  })

  // Lu : la fin des réponses est à l'écran, et aucune nouvelle n'est restée cachée.
  const shown = alive.length
  useEffect(() => {
    const mark = end.current
    if (!mark || !open || unread === 0 || last === undefined) return
    const watch = new IntersectionObserver((entries) => {
      if (document.hidden || !entries.some((e) => e.isIntersecting)) return
      watch.disconnect()
      if (missing > 0 && unread > shown) seen.current.onAll()
      else seen.current.onRead(last)
    })
    watch.observe(mark)
    return () => watch.disconnect()
  }, [open, unread, last, missing, shown])

  if (count === 0 && !open) return null
  const total = (
    <>
      <Icon name="thread" />
      <b>
        {count} {count > 1 ? 'réponses' : 'réponse'}
      </b>
    </>
  )
  const latest = alive.at(-1)
  if (!open)
    return (
      <button
        type="button"
        className="replies-preview"
        aria-expanded={false}
        onClick={onToggle}
        data-testid="replies-toggle"
      >
        {total}
        {unread > 0 && (
          <span className="pill ok" data-testid="replies-new">
            {unread} {unread > 1 ? 'nouvelles' : 'nouvelle'}
          </span>
        )}
        <span className="replies-faces" aria-hidden>
          {post.thread?.people.map((id) => (
            <Face key={id} person={people.get(id)} />
          ))}
        </span>
        {latest && (
          <span className="replies-last">
            <strong>{people.get(latest.author_id)?.given_name ?? nameOf(latest.author_id)}</strong>{' '}
            : {summary(latest, nameOf)}
          </span>
        )}
      </button>
    )
  return (
    <div className="replies" data-testid="replies">
      {count > 0 ? (
        <button
          type="button"
          className="replies-toggle"
          aria-expanded
          onClick={onToggle}
          data-testid="replies-toggle"
        >
          {total} · Masquer
        </button>
      ) : (
        <button
          type="button"
          className="replies-toggle"
          onClick={onToggle}
          data-testid="answer-cancel"
        >
          Ne pas répondre
        </button>
      )}
      <div className="replies-open">
        {missing > 0 && (
          <button type="button" className="replies-more" onClick={onAll} data-testid="replies-more">
            {missing > 1 ? `Voir les ${missing} autres réponses` : "Voir l'autre réponse"}
          </button>
        )}
        <ol>{children}</ol>
        <span ref={end} aria-hidden />
        {composer}
      </div>
    </div>
  )
}
