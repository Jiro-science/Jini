import { useState } from 'react'

import { formatClock, formatWhen } from './dates'
import Card from './Card'
import Poll from './Poll'
import {
  attachmentUrl,
  type Attachment,
  type Contact,
  type Message,
  type ReactionCode,
} from './api'
import { fullName } from './names'
import { Face } from './people'
import { PRIORITY_LABELS } from './priority'
import { REACTIONS } from './reactions'
import { decodeMentions } from './mentions'
import { MessageText } from './text'
import Icon from '../components/Icon'

function size(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} Ko`
  return `${(bytes / 1024 / 1024).toFixed(1).replace('.', ',')} Mo`
}

function Files({ files }: { files: Attachment[] }) {
  return (
    <ul className="message-files">
      {files.map((file) => (
        <li key={file.id}>
          <a
            href={attachmentUrl(file.id)}
            className={file.image ? 'message-image' : 'message-file'}
            target={file.image ? '_blank' : undefined}
            download={file.image ? undefined : file.name}
            rel="noreferrer"
            data-testid="message-file"
          >
            {file.image ? (
              <img src={attachmentUrl(file.id)} alt={file.name} loading="lazy" />
            ) : (
              <>
                <Icon name="files" />
                <span>
                  {file.name}
                  <small>
                    {file.kind.toUpperCase()}, {size(file.size_bytes)}
                  </small>
                </span>
              </>
            )}
          </a>
          {file.image && (
            <a
              className="message-download"
              href={attachmentUrl(file.id)}
              download={file.name}
              data-testid="image-download"
            >
              <Icon name="outcome" />
              Télécharger
              <span className="sr-only"> {file.name}</span>
            </a>
          )}
        </li>
      ))}
    </ul>
  )
}

export default function MessageItem({
  message,
  author,
  me,
  first,
  fresh,
  nameOf,
  canAct,
  highlighted,
  onReact,
  onReply,
  onMore,
  onJump,
  onThread,
  onVote,
  onClosePoll,
}: {
  message: Message
  author: Contact | undefined
  me: string
  /** Premier d'une suite du même auteur : avec son nom et son portrait. */
  first: boolean
  /** Arrivé pendant la lecture. */
  fresh: boolean
  nameOf: (id: string) => string
  canAct: boolean
  highlighted: boolean
  onReact: (reaction: ReactionCode, active: boolean) => void
  onReply: () => void
  onMore: () => void
  onJump: (id: string) => void
  /** Ouvre le fil sous ce message ; absent quand on y est déjà. */
  onThread?: () => void
  onVote: (option: string) => void
  onClosePoll: () => void
}) {
  const reply = message.reply_to
  // Réactions déjà là à l'affichage : seule une nouvelle grossit brièvement.
  const [settled] = useState(
    () => new Set(message.reactions.map((r) => `${r.reaction}-${r.people.length}`)),
  )
  return (
    <li
      id={`message-${message.id}`}
      className={`message${first ? ' first' : ''}${highlighted ? ' highlighted' : ''}${fresh ? ' fresh' : ''}`}
      data-testid="message"
    >
      {first ? <Face person={author} /> : <span className="message-gap" aria-hidden />}
      <div className="message-main">
        <p className="message-head">
          <strong className={first ? undefined : 'sr-only'}>
            {author ? fullName(author) : nameOf(message.author_id)}
          </strong>{' '}
          <time dateTime={message.at}>{formatClock(message.at)}</time>
          {message.priority !== 'normal' && (
            <span
              className={message.priority === 'urgent' ? 'pill ko' : 'pill attente'}
              data-testid="message-priority"
            >
              {PRIORITY_LABELS[message.priority]}
            </span>
          )}
          {message.pinned && <span className="message-mark">Épinglé</span>}
          {message.saved && <span className="message-mark">Enregistré</span>}
        </p>
        {message.deleted ? (
          <p className="message-deleted">Message supprimé</p>
        ) : (
          <>
            {message.forwarded_author && (
              <small className="message-forwarded" data-testid="message-forwarded">
                <Icon name="forward" /> Transféré, écrit par {nameOf(message.forwarded_author)}
              </small>
            )}
            {reply && (
              <button type="button" className="message-reply" onClick={() => onJump(reply.id)}>
                <strong>{nameOf(reply.author_id)}</strong>
                <span>
                  {reply.excerpt
                    ? decodeMentions(reply.excerpt, nameOf).text
                    : 'Message non disponible'}
                </span>
              </button>
            )}
            {message.body && <MessageText body={message.body} nameOf={nameOf} me={me} />}
            {message.card && <Card content={message.card.content} />}
            {message.poll && (
              <Poll
                poll={message.poll}
                me={me}
                mine={message.author_id === me}
                nameOf={nameOf}
                canAnswer={canAct}
                onVote={onVote}
                onClose={onClosePoll}
              />
            )}
            {message.edited && <small className="message-edited">modifié</small>}
            {message.attachments.length > 0 && <Files files={message.attachments} />}
            {message.reactions.length > 0 && (
              <ul className="reactions">
                {message.reactions.map(({ reaction, people }) => {
                  const known = REACTIONS.find((r) => r.code === reaction)
                  const mine = people.includes(me)
                  const count = `${reaction}-${people.length}`
                  return (
                    <li key={count}>
                      <button
                        type="button"
                        className={settled.has(count) ? 'reaction' : 'reaction new'}
                        aria-pressed={mine}
                        aria-label={`${known?.label} : ${people.map(nameOf).join(', ')}`}
                        title={people.map(nameOf).join(', ')}
                        disabled={!canAct}
                        onClick={() => onReact(reaction, !mine)}
                        data-testid={`reaction-${reaction}`}
                      >
                        <span aria-hidden>{known?.sign}</span> {people.length}
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </>
        )}
        {message.thread && onThread && (
          <button
            type="button"
            className="message-thread"
            onClick={onThread}
            data-testid="open-thread"
          >
            <Icon name="thread" />
            <strong>
              {message.thread.replies} {message.thread.replies > 1 ? 'réponses' : 'réponse'}
            </strong>
            {message.thread.unread > 0 && (
              <span className="count">
                {message.thread.unread}
                <span className="sr-only"> non lues</span>
              </span>
            )}
            <small>{formatWhen(message.thread.last_at)}</small>
          </button>
        )}
      </div>
      {/* Un message supprimé se signale encore : le supprimer ne l'efface pas aussitôt. */}
      {(!message.deleted || message.author_id !== me) && (
        <div className="message-tools">
          {canAct && !message.deleted && (
            <button type="button" className="icon-button" aria-label="Répondre" onClick={onReply}>
              <Icon name="reply" />
            </button>
          )}
          <button
            type="button"
            className="icon-button"
            aria-label="Réagir et autres actions"
            onClick={onMore}
            data-testid="message-more"
          >
            <Icon name="more" />
          </button>
        </div>
      )}
    </li>
  )
}
