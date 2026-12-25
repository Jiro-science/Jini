import { memo, useRef, useState } from 'react'

import { formatClock } from './dates'
import Card from './Card'
import Poll from './Poll'
import {
  attachmentUrl,
  type Attachment,
  type Contact,
  type Message,
  type ReactionCode,
} from './api'
import { fullName, hueOf } from './names'
import { PersonName } from './people'
import { PRIORITY_LABELS } from './priority'
import { REACTIONS } from './reactions'
import { excerptOf } from './mentions'
import { formatSize } from './size'
import { MessageText } from './text'
import { useTouch } from './touch'
import Icon from '../components/Icon'
import { of } from '../format'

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

export type Tick = 'sending' | 'sent' | 'arrived' | 'read'
const TICKS = {
  sending: { icon: 'clock', label: 'Envoi' },
  sent: { icon: 'sent', label: 'Envoyé' },
  arrived: { icon: 'seen', label: 'Arrivé' },
  read: { icon: 'seen', label: 'Lu' },
} as const

const QUICK = REACTIONS.slice(0, 3)

function MessageItem({
  message,
  author,
  people,
  me,
  first,
  fresh,
  named,
  tick,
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
  /** Première bulle d'une série du même auteur. */
  first: boolean
  /** Arrivé pendant la lecture. */
  fresh: boolean
  /** Groupe ou canal : le nom de l'auteur en tête de chaque série. */
  named: boolean
  /** Où en est ce message, s'il est de moi : envoyé, arrivé chez tous, lu par tous. */
  tick: Tick | null
  nameOf: (id: string) => string
  canAct: boolean
  highlighted: boolean
  onReact: (message: Message, reaction: ReactionCode, active: boolean) => void
  onReply: (message: Message) => void
  onMore: (message: Message) => void
  onJump: (id: string) => void
  onVote: (message: Message, option: string | null) => Promise<boolean>
  onClosePoll: (message: Message) => void
}) {
  const reply = message.reply_to
  // Réactions déjà là à l'affichage : seule une nouvelle grossit brièvement.
  const [settled] = useState(
    () => new Set(message.reactions.map((r) => `${r.reaction}-${r.people.length}`)),
  )
  const [wasPinned] = useState(message.pinned)
  // En cours d'envoi : encore rien à en faire.
  const actionable = tick !== 'sending' && (!message.deleted || message.author_id !== me)
  const chosen = useRef(false)
  const touch = useTouch({
    onHold: actionable ? () => onMore(message) : undefined,
    onSwipe: canAct && actionable && !message.deleted ? () => onReply(message) : undefined,
  })
  const mine = message.author_id === me
  const name = author ? fullName(author) : nameOf(message.author_id)
  const banner = message.banner && !message.deleted
  const block = message.card || message.poll || message.attachments.length > 0
  const state = [
    banner ? 'bandeau' : mine ? 'mien' : 'autre',
    first && 'first',
    highlighted && 'highlighted',
    fresh && 'fresh',
    message.reactions.length > 0 && 'reacted',
  ]
  const time = <time dateTime={message.at}>{formatClock(message.at)}</time>
  return (
    <li
      id={`message-${message.id}`}
      className={['message', ...state].filter(Boolean).join(' ')}
      data-testid="message"
      onPointerDownCapture={() => {
        // Noté avant le clic droit, qui choisit lui-même un mot sous macOS.
        chosen.current = Boolean(getSelection()?.toString())
      }}
      onContextMenu={(event) => {
        // Clic droit : les actions, sauf sur un lien ou un texte choisi, où le navigateur a les
        // siennes.
        if (!actionable || (event.target as Element).closest('a, button, img')) return
        if (chosen.current) return
        event.preventDefault()
        if (matchMedia('(pointer: fine)').matches) onMore(message)
      }}
      {...touch}
    >
      {canAct && !message.deleted && (
        <span className="message-swipe" aria-hidden>
          <Icon name="reply" />
        </span>
      )}
      <div className="bubble">
        {banner && <Icon name="megaphone" />}
        <p
          className={
            !banner && first && named && !mine
              ? `message-author hue-${hueOf(message.author_id)}`
              : 'sr-only'
          }
        >
          {author && !mine && named && first && !banner ? (
            <PersonName id={author.id} name={name} />
          ) : (
            name
          )}
        </p>
        {message.priority !== 'normal' && (
          <span
            className={message.priority === 'urgent' ? 'pill ko' : 'pill attente'}
            data-testid="message-priority"
          >
            {PRIORITY_LABELS[message.priority]}
          </span>
        )}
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
                  {reply.excerpt ? excerptOf(reply.excerpt, nameOf) : 'Message non disponible'}
                </span>
              </button>
            )}
            {message.title && (
              <h3 className="message-title" data-testid="message-title">
                {message.title}
              </h3>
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
                mine={mine}
                nameOf={nameOf}
                canAnswer={canAct}
                onVote={(option) => onVote(message, option)}
                onClose={() => onClosePoll(message)}
              />
            )}
            {message.attachments.length > 0 && <Files files={message.attachments} />}
          </>
        )}
        <p
          className={
            block || message.deleted || !message.body ? 'message-foot' : 'message-foot tucked'
          }
        >
          {message.pinned && !banner && (
            <span className={wasPinned ? 'message-mark' : 'message-mark new'} title="Épinglé">
              <Icon name="pin" />
              <span className="sr-only">Épinglé</span>
            </span>
          )}
          {message.saved && (
            <span className="message-mark" title="Enregistré">
              <Icon name="bookmark" />
              <span className="sr-only">Enregistré</span>
            </span>
          )}
          {message.edited && <span className="message-edited">modifié</span>}
          {banner ? (
            <span>
              Bandeau {of(name)}, {time}
            </span>
          ) : (
            time
          )}
          {mine && !banner && !message.deleted && tick && (
            <span
              className="message-seen"
              data-tick={tick}
              title={TICKS[tick].label}
              data-testid="message-seen"
            >
              <Icon name={TICKS[tick].icon} />
              <span className="sr-only">{TICKS[tick].label}</span>
            </span>
          )}
        </p>
        {!message.deleted && message.reactions.length > 0 && (
          <ul className="reactions">
            {message.reactions.map(({ reaction, people: from }) => {
              const known = REACTIONS.find((r) => r.code === reaction)
              const chosen = from.includes(me)
              const count = `${reaction}-${from.length}`
              return (
                <li key={count}>
                  <button
                    type="button"
                    className={settled.has(count) ? 'reaction' : 'reaction new'}
                    aria-pressed={chosen}
                    aria-label={`${known?.label} : ${from.map(nameOf).join(', ')}`}
                    title={from.map(nameOf).join(', ')}
                    disabled={!canAct}
                    onClick={() => onReact(message, reaction, !chosen)}
                    data-testid={`reaction-${reaction}`}
                  >
                    <span aria-hidden>{known?.sign}</span> {from.length}
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
      {/* Un message supprimé se signale encore : le supprimer ne l'efface pas aussitôt. */}
      {actionable && (
        <div className="message-tools">
          {canAct && !message.deleted && (
            <>
              {QUICK.map(({ code, sign, label }) => {
                const chosen = message.reactions.some(
                  (r) => r.reaction === code && r.people.includes(me),
                )
                return (
                  <button
                    key={code}
                    type="button"
                    className="icon-button pointer-only"
                    aria-label={label}
                    title={label}
                    aria-pressed={chosen}
                    onClick={() => onReact(message, code, !chosen)}
                    data-testid={`quick-${code}`}
                  >
                    <span aria-hidden>{sign}</span>
                  </button>
                )
              })}
              <button
                type="button"
                className="icon-button pointer-only"
                aria-label="Répondre"
                onClick={() => onReply(message)}
                data-testid="message-answer"
              >
                <Icon name="reply" />
              </button>
            </>
          )}
          <button
            type="button"
            className="icon-button"
            aria-label="Réagir et autres actions"
            onClick={() => onMore(message)}
            data-testid="message-more"
          >
            <Icon name="more" />
          </button>
        </div>
      )}
    </li>
  )
}

/** Redessinée seulement si le message, ou ce qui l'entoure, a changé. */
export default memo(MessageItem)
