import { useState } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import { createPoll, type Message, type Poll as PollContent } from './api'

const MAX_OPTIONS = 10
const NOT_A_VOTE = 'Simple avis : ce sondage ne vaut ni vote, ni décision.'

/** Un sondage et ses réponses : chacun voit qui a répondu quoi. */
export default function Poll({
  poll,
  me,
  mine,
  nameOf,
  canAnswer,
  onVote,
  onClose,
}: {
  poll: PollContent
  me: string
  /** La personne connectée a posé la question. */
  mine: boolean
  nameOf: (id: string) => string
  canAnswer: boolean
  onVote: (option: string) => void
  onClose: () => void
}) {
  const [closing, setClosing] = useState(false)
  const total = poll.options.reduce((sum, o) => sum + o.people.length, 0)
  const open = poll.closed_at === null
  return (
    <div className="poll" data-testid="poll">
      <ul>
        {poll.options.map((option) => {
          const chosen = option.people.includes(me)
          return (
            <li key={option.id}>
              <button
                type="button"
                className="poll-option"
                aria-pressed={chosen}
                disabled={!open || !canAnswer}
                onClick={() => !chosen && onVote(option.id)}
                data-testid="poll-option"
              >
                <span>{option.label}</span>
                <strong>
                  {option.people.length}
                  <span className="sr-only"> réponses</span>
                </strong>
                <progress aria-hidden max={Math.max(total, 1)} value={option.people.length} />
              </button>
              {option.people.length > 0 && <small>{option.people.map(nameOf).join(', ')}</small>}
            </li>
          )
        })}
      </ul>
      <p className="discreet">
        {open ? NOT_A_VOTE : `Sondage clos. ${NOT_A_VOTE}`}
        {open && mine && !closing && (
          <button type="button" onClick={() => setClosing(true)} data-testid="poll-close">
            Clore
          </button>
        )}
      </p>
      {open && closing && (
        <div className="actions">
          <span>Plus personne ne pourra répondre.</span>
          <button type="button" className="button secondary" onClick={() => setClosing(false)}>
            Laisser ouvert
          </button>
          <button
            type="button"
            className="button"
            onClick={() => {
              setClosing(false)
              onClose()
            }}
            data-testid="poll-close-confirm"
          >
            Clore le sondage
          </button>
        </div>
      )}
    </div>
  )
}

export function NewPoll({
  conversation,
  onCreated,
  onClose,
}: {
  conversation: string
  onCreated: (message: Message) => void
  onClose: () => void
}) {
  const [question, setQuestion] = useState('')
  const [options, setOptions] = useState(['', ''])
  const [sending, setSending] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  async function submit() {
    setSending(true)
    setFailure(null)
    try {
      onCreated(await createPoll(conversation, question, options))
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.reason
          ? error.reason
          : "Ce n'est pas passé. Réessayez dans un instant.",
      )
      setSending(false)
    }
  }

  return (
    <Dialog label="Nouveau sondage" onClose={onClose} testId="new-poll">
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        <h2>Nouveau sondage</h2>
        <p className="discreet">
          {NOT_A_VOTE} Chacun donne une réponse, modifiable, et tout le monde voit qui a répondu
          quoi.
        </p>
        <label>
          Question
          <input
            required
            maxLength={300}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            name="poll-question"
          />
        </label>
        {options.map((option, i) => (
          <label key={i}>
            Choix {i + 1}
            <input
              required
              maxLength={120}
              value={option}
              onChange={(event) =>
                setOptions(options.map((o, n) => (n === i ? event.target.value : o)))
              }
              name={`poll-option-${i + 1}`}
            />
          </label>
        ))}
        <div className="actions">
          {options.length > 2 && (
            <button
              type="button"
              onClick={() => setOptions(options.slice(0, -1))}
              data-testid="poll-remove-option"
            >
              Retirer le dernier choix
            </button>
          )}
          {options.length < MAX_OPTIONS && (
            <button
              type="button"
              onClick={() => setOptions([...options, ''])}
              data-testid="poll-add-option"
            >
              Ajouter un choix
            </button>
          )}
        </div>
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <div className="actions">
          <button type="submit" className="button" disabled={sending} data-testid="poll-send">
            Envoyer le sondage
          </button>
        </div>
      </form>
    </Dialog>
  )
}
