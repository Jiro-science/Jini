import { useRef, useState, type PointerEvent } from 'react'

import { formatClock, formatMoment } from './dates'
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
import { PersonFace, PersonName } from './people'
import { PRIORITY_LABELS } from './priority'
import { REACTIONS } from './reactions'
import { excerptOf } from './mentions'
import { formatSize } from './size'
import { MessageText } from './text'
import Icon from '../components/Icon'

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
                    {file.kind.toUpperCase()}, {formatSize(file.size_bytes)}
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

const HOLD = 500
const QUICK = REACTIONS.slice(0, 3)

export default function MessageItem({
  message,
  author,
  people,
  me,
  first,
  fresh,
  dated = false,
  channel = false,
  nameOf,
  canAct,
  highlighted,
  onReact,
  onReply,
  onMore,
  onJump,
  onVote,
  onClosePoll,
}: {
  message: Message
  author: Contact | undefined
  people: ReadonlyMap<string, Contact>
  me: string
  /** Premier d'une suite du même auteur : avec son nom et son portrait. */
  first: boolean
  /** Arrivé pendant la lecture. */
  fresh: boolean
  /** Heure avec le jour : réponse sous un message. */
  dated?: boolean
  /** Dans un canal : réactions rapides au survol, appui long au téléphone. */
  channel?: boolean
  nameOf: (id: string) => string
  canAct: boolean
  highlighted: boolean
  onReact: (reaction: ReactionCode, active: boolean) => void
  onReply: () => void
  onMore: () => void
  onJump: (id: string) => void
  onVote: (option: string | null) => Promise<boolean>
  onClosePoll: () => void
}) {
  const reply = message.reply_to
  // Réactions déjà là à l'affichage : seule une nouvelle grossit brièvement.
  const [settled] = useState(
    () => new Set(message.reactions.map((r) => `${r.reaction}-${r.people.length}`)),
  )
  const [wasPinned] = useState(message.pinned)
  const hold = useRef<{ timer: number; x: number; y: number } | null>(null)
  const actionable = !message.deleted || message.author_id !== me
  function letGo() {
    if (hold.current) window.clearTimeout(hold.current.timer)
    hold.current = null
  }
  const touch =
    channel && actionable
      ? {
          onPointerDown: (event: PointerEvent) => {
            letGo()
            if (event.pointerType !== 'touch' || (event.target as Element).closest('a, button'))
              return
            const timer = window.setTimeout(() => {
              hold.current = null
              onMore()
            }, HOLD)
            hold.current = { timer, x: event.clientX, y: event.clientY }
          },
          // Le doigt glisse : la page défile.
          onPointerMove: (event: PointerEvent) => {
            const from = hold.current
            if (from && Math.hypot(event.clientX - from.x, event.clientY - from.y) > 10) letGo()
          },
          onPointerUp: letGo,
          onPointerCancel: letGo,
        }
      : {}
  const name = author ? fullName(author) : nameOf(message.author_id)
  return (
    <li
      id={`message-${message.id}`}
      className={`message${first ? ' first' : ''}${highlighted ? ' highlighted' : ''}${fresh ? ' fresh' : ''}`}
      data-testid="message"
      {...touch}
    >
      {first ? <PersonFace person={author} /> : <span className="message-gap" aria-hidden />}
      <div className="message-main">
        <p className="message-head">
          <strong className={first ? undefined : 'sr-only'}>
            {first && author ? <PersonName id={author.id} name={name} /> : name}
          </strong>{' '}
          <time dateTime={message.at}>{(dated ? formatMoment : formatClock)(message.at)}</time>
          {message.priority !== 'normal' && (
            <span
              className={message.priority === 'urgent' ? 'pill ko' : 'pill attente'}
              data-testid="message-priority"
            >
              {PRIORITY_LABELS[message.priority]}
            </span>
          )}
          {message.pinned && (
            <span className={wasPinned ? 'message-mark' : 'message-mark new'}>Épinglé</span>
          )}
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
            {message.title && (
              <h3 className="message-title" data-testid="message-title">
                {message.title}
              </h3>
            )}
            {reply && (
              <button type="button" className="message-reply" onClick={() => onJump(reply.id)}>
                <strong>{nameOf(reply.author_id)}</strong>
                <span>
                  {reply.excerpt ? excerptOf(reply.excerpt, nameOf) : 'Message non disponible'}
                </span>
              </button>
            )}
            {message.body && !message.poll && (
              <MessageText body={message.body} nameOf={nameOf} me={me} />
            )}
            {message.card && <Card content={message.card.content} />}
            {message.poll && (
              <Poll
                poll={message.poll}
                question={<MessageText body={message.body ?? ''} nameOf={nameOf} me={me} />}
                people={people}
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
                {message.reactions.map(({ reaction, people: from }) => {
                  const known = REACTIONS.find((r) => r.code === reaction)
                  const mine = from.includes(me)
                  const count = `${reaction}-${from.length}`
                  return (
                    <li key={count}>
                      <button
                        type="button"
                        className={settled.has(count) ? 'reaction' : 'reaction new'}
                        aria-pressed={mine}
                        aria-label={`${known?.label} : ${from.map(nameOf).join(', ')}`}
                        title={from.map(nameOf).join(', ')}
                        disabled={!canAct}
                        onClick={() => onReact(reaction, !mine)}
                        data-testid={`reaction-${reaction}`}
                      >
                        <span aria-hidden>{known?.sign}</span> {from.length}
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </>
        )}
      </div>
      {/* Un message supprimé se signale encore : le supprimer ne l'efface pas aussitôt. */}
      {actionable && (
        <div className="message-tools">
          {canAct && !message.deleted && (
            <>
              {channel &&
                QUICK.map(({ code, sign, label }) => {
                  const mine = message.reactions.some(
                    (r) => r.reaction === code && r.people.includes(me),
                  )
                  return (
                    <button
                      key={code}
                      type="button"
                      className="icon-button pointer-only"
                      aria-label={label}
                      title={label}
                      aria-pressed={mine}
                      onClick={() => onReact(code, !mine)}
                      data-testid={`quick-${code}`}
                    >
                      <span aria-hidden>{sign}</span>
                    </button>
                  )
                })}
              <button
                type="button"
                className={`icon-button pointer-only${channel ? ' written' : ''}`}
                aria-label="Répondre"
                onClick={onReply}
                data-testid="message-answer"
              >
                <Icon name={channel ? 'thread' : 'reply'} />
                {channel && 'Répondre'}
              </button>
            </>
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
