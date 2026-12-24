import { useEffect, useState, type ReactNode } from 'react'

import Icon, { type IconName } from '../components/Icon'
import { fetchActivity, readActivity, type ActivityItem, type Contact, type Overview } from './api'
import { formatWhen, isToday } from './dates'
import { failureOf } from './failure'
import { withoutMarks } from './markup'
import { Face } from './people'
import { REACTIONS } from './reactions'

type Filter = 'all' | 'unread' | 'mentions' | 'replies' | 'reactions'
const FILTERS: Record<Filter, string> = {
  all: 'Tout',
  unread: 'Non lus',
  mentions: 'Mentions',
  replies: 'Réponses',
  reactions: 'Réactions',
}
const ICONS: Record<ActivityItem['kind'], IconName> = {
  mention: 'account',
  everyone: 'people',
  reply: 'reply',
  reaction: 'check',
  added: 'plus',
  important: 'alert',
  pinned: 'pin',
}

function kept(item: ActivityItem, filter: Filter): boolean {
  if (filter === 'unread') return item.unread
  if (filter === 'mentions') return item.kind === 'mention' || item.kind === 'everyone'
  if (filter === 'replies') return item.kind === 'reply'
  return filter === 'all' || item.kind === 'reaction'
}

/** Plusieurs personnes qui réagissent pareil au même message : une ligne. */
function together(items: ActivityItem[]): (ActivityItem & { others: number })[] {
  const lines = new Map<string, ActivityItem & { others: number }>()
  items.forEach((item, i) => {
    const key =
      item.kind === 'reaction' ? `${item.message_id}:${item.reaction}:${item.unread}` : String(i)
    const known = lines.get(key)
    if (known) known.others += 1
    else lines.set(key, { ...item, others: 0 })
  })
  return [...lines.values()]
}

/** Ce qui s'est passé pour moi dans la messagerie, depuis 30 jours. */
export default function Activity({
  overview,
  people,
  nameOf,
  onOpen,
  onRead,
}: {
  overview: Overview
  people: ReadonlyMap<string, Contact>
  nameOf: (id: string) => string
  onOpen: (conversation: string, message: string | null, thread: string | null) => void
  onRead: () => void
}) {
  const [items, setItems] = useState<ActivityItem[] | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [failure, setFailure] = useState<string | null>(null)

  // Relu à chaque relecture de la liste : une nouveauté, ou une conversation qui se ferme.
  useEffect(() => {
    let current = true
    fetchActivity(true).then(
      (found) => {
        if (!current) return
        setItems(found.items)
        setFailure(null)
      },
      (error: unknown) => current && setFailure(failureOf(error)),
    )
    return () => {
      current = false
    }
  }, [overview])

  const lines = together(items?.filter((item) => kept(item, filter)) ?? [])
  const today = lines.filter((item) => isToday(item.at))
  const before = lines.filter((item) => !today.includes(item))
  const newest = items?.[0]

  const list = (title: string, shown: typeof lines) =>
    shown.length > 0 && (
      <section>
        <h2>{title}</h2>
        <ul>
          {shown.map((item) => {
            const line = overview.conversations.find((c) => c.id === item.conversation_id)
            const team = overview.teams.find((t) => t.id === line?.team_id)
            return (
              <li key={`${item.kind}-${item.at}-${item.by}-${item.message_id}`}>
                <button
                  type="button"
                  className="conversation activity"
                  data-unread={item.unread}
                  onClick={() => onOpen(item.conversation_id, item.message_id, item.thread_id)}
                  data-testid="activity"
                  data-kind={item.kind}
                >
                  <span className="activity-face">
                    <Face person={people.get(item.by)} />
                    <span className="activity-kind" data-kind={item.kind}>
                      <Icon name={ICONS[item.kind]} />
                    </span>
                  </span>
                  <span className="activity-main">
                    <span>
                      <strong>{nameOf(item.by)}</strong> {happened(item, line?.name, team?.name)}
                    </span>
                    <small>
                      {[
                        line?.kind !== 'direct' && item.kind !== 'added' && line?.name,
                        item.team_id ? null : team?.name,
                        formatWhen(item.at),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </small>
                    {item.excerpt && (
                      <small>
                        {item.title && item.kind !== 'reply' && <b>{item.title} : </b>}«{' '}
                        {withoutMarks(item.excerpt)} »
                      </small>
                    )}
                  </span>
                  {item.unread && (
                    <span className="activity-new">
                      <span className="sr-only">Non lu</span>
                    </span>
                  )}
                </button>
              </li>
            )
          })}
        </ul>
      </section>
    )

  return (
    <>
      <div className="conversations-search">
        <div className="filters" role="group" aria-label="Filtrer">
          {(Object.keys(FILTERS) as Filter[]).map((name) => (
            <button
              key={name}
              type="button"
              className="chip"
              aria-pressed={filter === name}
              onClick={() => setFilter(name)}
              data-testid={`activity-${name}`}
            >
              {FILTERS[name]}
            </button>
          ))}
        </div>
        {newest && items?.some((item) => item.unread) && (
          <button
            type="button"
            className="activity-read"
            onClick={() =>
              readActivity(newest.at).then(onRead, (error: unknown) => setFailure(failureOf(error)))
            }
            data-testid="activity-read"
          >
            Tout marquer comme lu
          </button>
        )}
      </div>
      <div className="conversations-list" data-testid="activity-list">
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        {!items && !failure && <p role="status">Chargement…</p>}
        {items && lines.length === 0 && (
          <p className="discreet">
            {filter === 'all' ? 'Rien depuis 30 jours.' : 'Rien ici depuis 30 jours.'}
          </p>
        )}
        {list("Aujourd'hui", today)}
        {list('Plus tôt', before)}
      </div>
    </>
  )
}

function happened(
  item: ActivityItem & { others: number },
  conversation?: string,
  team?: string,
): ReactNode {
  switch (item.kind) {
    case 'mention':
      return 'vous mentionne'
    case 'everyone':
      return 'a prévenu tout le monde'
    case 'reply':
      if (item.thread_id && item.title)
        return (
          <>
            a répondu dans <strong>{item.title}</strong>
          </>
        )
      return item.thread_id ? 'a répondu dans un fil que vous suivez' : 'vous a répondu'
    case 'important':
      return 'a envoyé un message important'
    case 'pinned':
      return 'a épinglé un message'
    case 'reaction': {
      const sign = REACTIONS.find((r) => r.code === item.reaction)
      return (
        <>
          {item.others > 0 &&
            `et ${item.others} ${item.others > 1 ? 'autres ont' : 'autre ont'} réagi `}
          {item.others === 0 && 'a réagi '}
          <span role="img" aria-label={sign?.label}>
            {sign?.sign}
          </span>{' '}
          à votre message
        </>
      )
    }
    case 'added':
      return item.team_id ? (
        <>
          vous ajoute à l'équipe <strong>{team}</strong>
        </>
      ) : (
        <>
          vous ajoute à <strong>{conversation}</strong>
          {item.shared_history && ", avec l'historique de votre conversation à deux"}
        </>
      )
  }
}
