import { useRef, useState, type ReactNode } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import { FormFoot } from '../components/Fields'
import Icon from '../components/Icon'
import { createPoll, type Contact, type Message, type Poll as PollContent } from './api'
import { formatInstant } from './dates'
import { Face } from './people'

const MAX_OPTIONS = 10
/** Photos montrées sur une ligne. */
const FACES = 3
const NOT_A_VOTE = 'Simple avis : ce sondage ne vaut ni vote, ni décision.'

const both = new Intl.ListFormat('fr-FR')
const quoted = (labels: string[]) => both.format(labels.map((l) => `«\u00a0${l}\u00a0»`))
const several = (count: number, one: string, many: string) => `${count} ${count > 1 ? many : one}`

/** Un sondage : les résultats restent visibles, et on répond en touchant une ligne. */
export default function Poll({
  poll,
  question,
  people,
  me,
  mine,
  nameOf,
  canAnswer,
  onVote,
  onClose,
}: {
  poll: PollContent
  question: ReactNode
  people: ReadonlyMap<string, Contact>
  me: string
  /** La personne connectée a posé la question. */
  mine: boolean
  nameOf: (id: string) => string
  canAnswer: boolean
  /** null : retirer sa réponse. Faux : ce n'est pas passé. */
  onVote: (option: string | null) => Promise<boolean>
  onClose: () => void
}) {
  const [closing, setClosing] = useState(false)
  const [detailed, setDetailed] = useState(false)
  // Mon choix (null : retiré) se voit tout de suite, le serveur suit. Un seul envoi à la fois :
  // des clics rapides arriveraient sinon dans le désordre ; seul le dernier compte.
  const [wanted, setWanted] = useState<string | null>()
  const latest = useRef<string | null>(null)
  const sending = useRef(false)
  const options =
    wanted === undefined
      ? poll.options
      : poll.options.map((o) => {
          const others = o.people.filter((id) => id !== me)
          return { ...o, people: o.id === wanted ? [...others, me] : others }
        })
  const total = options.reduce((sum, o) => sum + o.people.length, 0)
  const most = Math.max(1, ...options.map((o) => o.people.length))
  const open = poll.closed_at === null
  const answered = options.find((o) => o.people.includes(me))
  const leaders = open ? [] : options.filter((o) => o.people.length === most)

  async function vote(option: string) {
    latest.current = answered?.id === option ? null : option
    setWanted(latest.current)
    if (sending.current) return
    sending.current = true
    try {
      let sent: string | null
      do {
        sent = latest.current
        if (!(await onVote(sent))) break
      } while (latest.current !== sent)
    } finally {
      sending.current = false
      setWanted(undefined)
    }
  }

  let hint: string
  if (!open)
    hint =
      leaders.length === 0
        ? "Personne n'a voté."
        : leaders.length === 1
          ? `Résultat : ${quoted([leaders[0]?.label ?? ''])} arrive en tête.`
          : `Égalité entre ${quoted(leaders.map((o) => o.label))}.`
  else if (answered)
    hint =
      `Vous avez choisi ${quoted([answered.label])}.` +
      (canAnswer ? ' Touchez-le de nouveau pour retirer votre vote.' : '')
  else if (canAnswer) hint = 'Choisissez une réponse. Vous pourrez la changer.'
  else hint = 'Cette conversation est en lecture seule.'

  return (
    <section
      className="poll"
      aria-label="Sondage"
      data-answered={open && !!answered}
      data-testid="poll"
    >
      <p className="poll-head">
        <Icon name="poll" />
        {open ? 'Sondage · un seul choix' : 'Sondage'}
        {poll.closed_at && (
          <span className="pill" data-testid="poll-closed">
            Fermé le {formatInstant(poll.closed_at)}
          </span>
        )}
      </p>
      <div className="poll-question">{question}</div>
      <p className="poll-hint" role="status" data-testid="poll-hint">
        {hint}
      </p>
      <ul>
        {options.map((option) => {
          const count = option.people.length
          const chosen = open && option === answered
          const leads = leaders.includes(option)
          const share = total ? Math.round((count / total) * 100) : 0
          const line = (
            <>
              <span className="poll-fill" style={{ width: `${share}%` }} aria-hidden />
              {open && <span className="poll-mark" aria-hidden />}
              {leads && <Icon name="check" />}
              <span className="poll-label">
                {option.label}
                {leads && <span className="sr-only"> (en tête)</span>}
              </span>
              <span className="poll-faces" aria-hidden>
                {option.people.slice(0, FACES).map((id) => (
                  <Face key={id} person={people.get(id)} />
                ))}
              </span>
              <span className="poll-count">{several(count, 'vote', 'votes')}</span>
              <strong>{share} %</strong>
            </>
          )
          return (
            <li key={option.id}>
              {open && canAnswer ? (
                <button
                  type="button"
                  className="poll-option"
                  aria-pressed={chosen}
                  onClick={() => void vote(option.id)}
                  data-testid="poll-option"
                >
                  {line}
                </button>
              ) : (
                <div
                  className="poll-option"
                  data-chosen={chosen || undefined}
                  data-leads={leads || undefined}
                  data-testid="poll-option"
                >
                  {line}
                </div>
              )}
            </li>
          )
        })}
      </ul>
      <p className="poll-foot">
        <span data-testid="poll-turnout">
          {several(total, 'personne a voté', 'personnes ont voté')} sur {poll.readers}
        </span>
        {total > 0 && (
          <button type="button" onClick={() => setDetailed(true)} data-testid="poll-voters">
            Voir qui a voté
          </button>
        )}
      </p>
      <p className="poll-rule">
        <span>{NOT_A_VOTE}</span>
        {open && mine && canAnswer && !closing && (
          <button type="button" onClick={() => setClosing(true)} data-testid="poll-close">
            Fermer le sondage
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
            Fermer
          </button>
        </div>
      )}
      {detailed && (
        <Dialog label="Qui a voté" onClose={() => setDetailed(false)} testId="poll-voters-list">
          <div className="form poll-voters">
            <h2>Qui a voté</h2>
            {options.map((option) => (
              <section key={option.id}>
                <h3>
                  {option.label} <small>{several(option.people.length, 'vote', 'votes')}</small>
                </h3>
                <ul>
                  {option.people.map((id) => (
                    <li key={id}>
                      <Face person={people.get(id)} /> {nameOf(id)}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </Dialog>
      )}
    </section>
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
        <label className="lead-field">
          Question
          <input
            required
            data-first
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
        <FormFoot submit="Envoyer le sondage" busy={sending} testId="poll-send" />
      </form>
    </Dialog>
  )
}
