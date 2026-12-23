import { useEffect, useState } from 'react'

import Dialog from '../components/Dialog'
import Icon from '../components/Icon'
import { matches } from '../search'
import { fetchTopics, type Contact, type ReplyNotice, type Topic, type TopicList } from './api'
import { formatClock, formatWhen } from './dates'
import { failureOf } from './failure'
import { withoutMarks } from './markup'
import { Face } from './people'

/** Sujets actifs du canal, en haut de la discussion. */
export function TopicBand({
  topics,
  onOpen,
  onAll,
}: {
  topics: Topic[]
  onOpen: (topic: string) => void
  onAll: () => void
}) {
  return (
    <nav className="topic-band" aria-label="Sujets en cours" data-testid="topic-band">
      <strong>Sujets en cours</strong>
      <ul>
        {topics.map((topic) => (
          <li key={topic.message_id}>
            <button
              type="button"
              className="chip"
              data-unread={topic.unread > 0}
              title={topic.title}
              onClick={() => onOpen(topic.message_id)}
              data-testid="topic-chip"
            >
              <Icon name="documents" />
              <span>{topic.title}</span>
              <Unread count={topic.unread} />
            </button>
          </li>
        ))}
      </ul>
      <button type="button" className="topic-all" onClick={onAll} data-testid="all-topics">
        Tous les sujets
      </button>
    </nav>
  )
}

function Unread({ count }: { count: number }) {
  if (count === 0) return null
  return (
    <span className="count">
      {count}
      <span className="sr-only"> {count > 1 ? 'réponses non lues' : 'réponse non lue'}</span>
    </span>
  )
}

/** Tous les sujets du canal, avec une recherche dans leurs titres. */
export function AllTopics({
  conversation,
  nameOf,
  onOpen,
  onClose,
}: {
  conversation: string
  nameOf: (id: string) => string
  onOpen: (topic: string) => void
  onClose: () => void
}) {
  const [found, setFound] = useState<TopicList | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [query, setQuery] = useState('')

  useEffect(() => {
    fetchTopics(conversation).then(setFound, (error: unknown) => setFailure(failureOf(error)))
  }, [conversation])

  const shown = found?.topics.filter((topic) => matches(query, topic.title))
  return (
    <Dialog label="Tous les sujets" variant="panel" onClose={onClose} testId="topics">
      <div className="sheet">
        <div className="sheet-body">
          <h2>Tous les sujets</h2>
          {failure && (
            <p className="notice" role="alert">
              {failure}
            </p>
          )}
          {!found && !failure && <p role="status">Chargement…</p>}
          {found?.topics.length === 0 && (
            <p>Aucun sujet. « Ajouter un titre », sous votre message, en ouvre un.</p>
          )}
          {found && found.topics.length > 0 && (
            <label className="topic-search">
              Chercher un sujet
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                data-testid="topic-search"
              />
            </label>
          )}
          {query && shown?.length === 0 && <p role="status">Aucun sujet ne porte ce titre.</p>}
          <ul className="topic-list">
            {shown?.map((topic) => (
              <li key={topic.message_id}>
                <button
                  type="button"
                  onClick={() => onOpen(topic.message_id)}
                  data-testid="topic-line"
                >
                  <strong>{topic.title}</strong>
                  <Unread count={topic.unread} />
                  <small>
                    {nameOf(topic.author_id)} ·{' '}
                    {topic.replies > 0 &&
                      `${topic.replies} ${topic.replies > 1 ? 'réponses' : 'réponse'} · `}
                    {formatWhen(topic.last_at)}
                  </small>
                </button>
              </li>
            ))}
          </ul>
          {found && !found.complete && (
            <p className="discreet">Les sujets les plus anciens se trouvent par la recherche.</p>
          )}
        </div>
      </div>
    </Dialog>
  )
}

/** « Hortense a répondu dans … », à l'heure de la réponse ; un clic y mène. */
export function NoticeLine({
  notice,
  people,
  nameOf,
  onOpen,
}: {
  notice: ReplyNotice
  people: ReadonlyMap<string, Contact>
  nameOf: (id: string) => string
  onOpen: () => void
}) {
  const author = people.get(notice.author_id)
  const many = notice.replies > 1
  return (
    <li className="reply-notice">
      <button type="button" onClick={onOpen} data-testid="reply-notice">
        <Icon name="thread" />
        {!many && <Face person={author} />}
        <span>
          {many ? (
            <strong>{notice.replies} nouvelles réponses</strong>
          ) : (
            <strong>{author?.given_name ?? nameOf(notice.author_id)}</strong>
          )}{' '}
          {many ? 'dans' : notice.title ? 'a répondu dans' : 'a répondu à'}{' '}
          {notice.title ? (
            <b>{notice.title}</b>
          ) : notice.about ? (
            <>« {withoutMarks(notice.about)} »</>
          ) : (
            'un message supprimé'
          )}{' '}
          : {withoutMarks(notice.excerpt)}
        </span>
        <time dateTime={notice.at}>{formatClock(notice.at)}</time>
      </button>
    </li>
  )
}
