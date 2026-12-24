import { useCallback, useEffect, useState } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import {
  cancelScheduled,
  fetchLater,
  remindMessage,
  reschedule,
  type Hit,
  type Later as Upcoming,
  type Scheduled,
} from './api'
import { formatDate } from './dates'
import Editor from './Editor'
import { withoutMarks } from './markup'
import { decodeMentions, encodeMentions } from './mentions'
import { MessageText } from './text'
import When from './When'
import Waiting from '../components/Waiting'

const STATE: Record<Scheduled['state'], string | null> = {
  waiting: null,
  late: "Pas parti : plus d'une heure de retard",
  refused: 'Pas parti : vous ne pouvez plus y écrire',
}

/** Envois prévus et rappels, pour soi seul. */
export default function Later({
  nameOf,
  titleOf,
  onOpen,
  onClose,
  onChanged,
}: {
  nameOf: (id: string) => string
  titleOf: (conversation: string) => string
  onOpen: (hit: Hit) => void
  onClose: () => void
  onChanged: () => void
}) {
  const [found, setFound] = useState<Upcoming | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [editing, setEditing] = useState<Scheduled | null>(null)

  const load = useCallback(
    () =>
      fetchLater().then(setFound, () =>
        setFailure('La liste ne répond pas. Réessayez dans un instant.'),
      ),
    [],
  )
  useEffect(() => {
    void load()
  }, [load])

  async function run(action: () => Promise<unknown>) {
    setFailure(null)
    try {
      await action()
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.reason
          ? error.reason
          : "Ce n'est pas passé. Réessayez dans un instant.",
      )
    }
    await load()
    onChanged()
  }

  if (editing)
    return (
      <Change
        planned={editing}
        nameOf={nameOf}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null)
          void load()
          onChanged()
        }}
      />
    )

  return (
    <Dialog label="À venir" variant="panel" onClose={onClose} testId="later">
      <div className="sheet">
        <div className="sheet-body">
          <h2>À venir</h2>
          <p className="discreet">
            Vos envois prévus et vos rappels. Personne d'autre ne les voit.
          </p>
          {failure && (
            <p className="notice" role="alert">
              {failure}
            </p>
          )}
          {!found && !failure && <Waiting />}
          {found && (
            <>
              <h3>Messages prévus</h3>
              {found.scheduled.length === 0 && (
                <p>Aucun. « Envoyer plus tard », dans le « + » d'un message, en prévoit un.</p>
              )}
              <ul className="later-list">
                {found.scheduled.map((planned) => (
                  <li key={planned.id} data-testid="scheduled" data-state={planned.state}>
                    <p>
                      <strong>
                        {titleOf(planned.conversation_id) || 'Conversation plus accessible'}
                      </strong>
                      <small>{formatDate(planned.send_at)}</small>
                    </p>
                    {STATE[planned.state] && (
                      <span className="pill ko">{STATE[planned.state]}</span>
                    )}
                    <div className="later-text">
                      <MessageText body={planned.body} nameOf={nameOf} me="" />
                    </div>
                    <div className="later-actions">
                      {planned.state !== 'refused' && (
                        <>
                          <button
                            type="button"
                            onClick={() => setEditing(planned)}
                            data-testid="scheduled-edit"
                          >
                            Modifier
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void run(() => reschedule(planned.id, planned.body, new Date()))
                            }
                            data-testid="scheduled-now"
                          >
                            Envoyer maintenant
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        onClick={() => void run(() => cancelScheduled(planned.id))}
                        data-testid="scheduled-cancel"
                      >
                        {planned.state === 'refused' ? 'Effacer' : "Annuler l'envoi"}
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
              <h3>Rappels</h3>
              {found.reminders.length === 0 && (
                <p>Aucun. Les actions d'un message permettent de vous le rappeler.</p>
              )}
              <ul className="later-list">
                {found.reminders.map(({ message, remind_at, due }) => (
                  <li key={message.message_id} data-testid="reminder" data-due={due}>
                    <p>
                      <strong>{nameOf(message.author_id)}</strong>
                      <small>{formatDate(remind_at)}</small>
                    </p>
                    {due && <span className="pill attente">C'est l'heure</span>}
                    <p className="later-text">
                      {message.title && <b>{message.title} : </b>}
                      {withoutMarks(message.excerpt)}
                    </p>
                    <div className="later-actions">
                      <button
                        type="button"
                        onClick={() => onOpen(message)}
                        data-testid="reminder-open"
                      >
                        Voir le message
                      </button>
                      <button
                        type="button"
                        onClick={() => void run(() => remindMessage(message.message_id, null))}
                        data-testid="reminder-done"
                      >
                        {due ? "C'est fait" : 'Ne plus me le rappeler'}
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      </div>
    </Dialog>
  )
}

/** Le texte d'abord, puis le moment. */
function Change({
  planned,
  nameOf,
  onClose,
  onSaved,
}: {
  planned: Scheduled
  nameOf: (id: string) => string
  onClose: () => void
  onSaved: () => void
}) {
  const [initial] = useState(() => decodeMentions(planned.body, nameOf))
  const [text, setText] = useState(initial.text)
  const [timing, setTiming] = useState(false)
  const ready = text.trim() !== '' && text.length <= 4000

  if (timing)
    return (
      <When
        title="Quand l'envoyer ?"
        help="À l'heure de votre appareil."
        submit="Enregistrer"
        testId="scheduled-when"
        initial={planned.state === 'waiting' ? planned.send_at : undefined}
        onClose={() => setTiming(false)}
        onChoose={async (at) => {
          await reschedule(planned.id, encodeMentions(text, initial.called), at)
          onSaved()
        }}
      />
    )
  return (
    <Dialog label="Modifier le message prévu" onClose={onClose} testId="scheduled-change">
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          if (ready) setTiming(true)
        }}
      >
        <h2>Modifier le message prévu</h2>
        <div className="planned-editor">
          <Editor
            initial={initial.text}
            label="Message"
            formatting
            testId="scheduled-body"
            onChange={setText}
          />
        </div>
        <div className="actions">
          <button type="submit" className="button" disabled={!ready} data-testid="scheduled-next">
            Choisir le moment
          </button>
        </div>
      </form>
    </Dialog>
  )
}
