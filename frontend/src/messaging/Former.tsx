import { useEffect, useState } from 'react'

import Dialog from '../components/Dialog'
import ReasonForm from '../components/ReasonForm'
import {
  attachmentUrl,
  fetchFormer,
  reportMessage,
  type FormerGroup,
  type FormerMessage,
} from './api'
import Card from './Card'
import { formatDate } from './dates'
import { MessageText } from './text'

/** Groupes quittés : relire ce qui s'y est écrit pendant qu'on y était, et le signaler. */
export default function Former({
  groups,
  nameOf,
  me,
  onClose,
}: {
  groups: FormerGroup[]
  nameOf: (id: string) => string
  me: string
  onClose: () => void
}) {
  const [group, setGroup] = useState<FormerGroup | null>(
    groups.length === 1 ? (groups[0] ?? null) : null,
  )

  return (
    <Dialog label="Groupes quittés" variant="panel" onClose={onClose} testId="former">
      <div className="sheet">
        <div className="sheet-body conversation-details">
          <h2>{group ? group.name : 'Groupes quittés'}</h2>
          {group ? (
            <>
              <p>
                Vous relisez les messages du temps où vous étiez dans ce groupe, jusqu'au{' '}
                {formatDate(group.until)}. Vous ne pouvez plus y écrire, mais vous pouvez signaler
                un message.
              </p>
              <PastMessages
                load={(before) => fetchFormer(group.id, before)}
                nameOf={nameOf}
                me={me}
                canReport
              />
            </>
          ) : (
            <ul className="pinned-list">
              {groups.map((g) => (
                <li key={g.id}>
                  <button type="button" onClick={() => setGroup(g)} data-testid="former-group">
                    <strong>{g.name}</strong>
                    <small>Quitté le {formatDate(g.left_at)}</small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Dialog>
  )
}

/** Messages qui se relisent sans pouvoir y répondre. */
export function PastMessages({
  load,
  nameOf,
  me,
  canReport,
}: {
  load: (before?: number) => ReturnType<typeof fetchFormer>
  nameOf: (id: string) => string
  me: string
  canReport: boolean
}) {
  const [first] = useState(() => load)
  const [messages, setMessages] = useState<FormerMessage[] | null>(null)
  const [older, setOlder] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const [reporting, setReporting] = useState<string | null>(null)
  const [sent, setSent] = useState<{ id: string; handled: boolean } | null>(null)

  const failed = () => setFailure("Ce n'est pas passé. Réessayez dans un instant.")

  useEffect(() => {
    first().then(
      (page) => {
        setMessages(page.messages)
        setOlder(page.has_older)
      },
      () => setFailure('Ces messages ne sont plus lisibles, ou Jini ne répond pas.'),
    )
  }, [first])

  return (
    <>
      {failure && (
        <p className="notice" role="alert">
          {failure}
        </p>
      )}
      {older && messages && (
        <button
          type="button"
          className="button secondary"
          onClick={() =>
            void load(messages[0]?.seq).then((page) => {
              setMessages([...page.messages, ...messages])
              setOlder(page.has_older)
            }, failed)
          }
          data-testid="former-older"
        >
          Messages plus anciens
        </button>
      )}
      {messages?.length === 0 && <p>Aucun message.</p>}
      <ol className="reported-messages">
        {messages?.map((m) => (
          <li key={m.id} data-testid="former-message">
            <strong>{nameOf(m.author_id)}</strong> <small>{formatDate(m.at)}</small>
            {m.forwarded_author && <p>Transféré, écrit par {nameOf(m.forwarded_author)}</p>}
            {m.title && <h3 className="message-title">{m.title}</h3>}
            {m.deleted ? (
              <p className="message-deleted">Message supprimé</p>
            ) : (
              m.body && <MessageText body={m.body} nameOf={nameOf} me={me} />
            )}
            {!m.deleted && m.body === null && <p className="message-deleted">Message corrigé</p>}
            {m.card && <Card content={m.card.content} />}
            {m.options.length > 0 && <p>Choix proposés : {m.options.join(', ')}</p>}
            {m.attachments.map((file) => (
              <a key={file.id} href={attachmentUrl(file.id)} target="_blank" rel="noreferrer">
                {file.name}
              </a>
            ))}
            {sent?.id === m.id ? (
              <p role="status">
                {sent.handled
                  ? 'Signalement transmis.'
                  : 'Signalement enregistré, mais personne ne peut le traiter pour le moment.'}
              </p>
            ) : reporting === m.id ? (
              <ReasonForm
                label="Pourquoi signalez-vous ce message ?"
                name="reason"
                submit="Signaler"
                testId="former-report-form"
                onBack={() => setReporting(null)}
                onSubmit={async (reason) => {
                  try {
                    setSent({ id: m.id, handled: (await reportMessage(m.id, reason)).handled })
                    setReporting(null)
                    return true
                  } catch {
                    failed()
                    return false
                  }
                }}
              />
            ) : (
              canReport &&
              m.author_id !== me && (
                <div className="actions">
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setReporting(m.id)}
                    data-testid="former-report"
                  >
                    Signaler
                  </button>
                </div>
              )
            )}
          </li>
        ))}
      </ol>
    </>
  )
}
