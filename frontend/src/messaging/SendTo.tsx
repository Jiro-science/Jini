import { useEffect, useState, type ReactNode } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import { FormFoot } from '../components/Fields'
import SearchBox from '../components/SearchBox'
import { matches } from '../search'
import { fetchOverview, openDirect, type Overview } from './api'
import { fullName } from './names'

type Target = { key: string; name: string; where: string; conversation: string | null }

/** Conversations de la plus récente à la plus ancienne, puis les personnes jamais contactées. */
function targets({ conversations, teams, people, me }: Overview): Target[] {
  const known = new Set(conversations.map((c) => c.person_id))
  const teamName = new Map(teams.map((t) => [t.id, t.name]))
  return [
    ...conversations
      .toSorted((a, b) => (b.last?.at ?? '').localeCompare(a.last?.at ?? ''))
      .map((c) => ({
        key: c.id,
        name: c.name,
        where:
          c.kind === 'channel'
            ? (teamName.get(c.team_id ?? '') ?? 'Canal')
            : c.kind === 'group'
              ? 'Groupe'
              : 'Privé',
        conversation: c.id,
      })),
    ...people
      .filter((p) => p.contact && p.id !== me && !known.has(p.id))
      .map((p) => ({ key: p.id, name: fullName(p), where: 'Privé', conversation: null })),
  ]
}

/** Choisir une conversation, puis y envoyer quelque chose (carte ou message transféré). */
export default function SendTo({
  title,
  children,
  withText = false,
  onSend,
  onClose,
}: {
  title: string
  children?: ReactNode
  withText?: boolean
  onSend: (conversation: string, text: string) => Promise<unknown>
  onClose: () => void
}) {
  const [overview, setOverview] = useState<Overview | null>(null)
  const [query, setQuery] = useState('')
  const [chosen, setChosen] = useState<Target | null>(null)
  const [text, setText] = useState('')
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sentTo, setSentTo] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchOverview(false, controller.signal).then(setOverview, () => {
      if (!controller.signal.aborted) setFailure('La messagerie ne répond pas. Réessayez.')
    })
    return () => controller.abort()
  }, [])

  async function submit() {
    if (!chosen) return
    setBusy(true)
    setFailure(null)
    try {
      const conversation = chosen.conversation ?? (await openDirect(chosen.key)).id
      await onSend(conversation, text.trim())
      setSentTo(conversation)
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.reason
          ? error.reason
          : "Ce n'est pas passé. Réessayez dans un instant.",
      )
    } finally {
      setBusy(false)
    }
  }

  const shown = overview ? targets(overview).filter((t) => matches(query, t.name)) : []

  return (
    <Dialog label={title} onClose={onClose} testId="send-to">
      <form
        className="form new-conversation"
        onSubmit={(event) => {
          event.preventDefault()
          if (chosen && !busy) void submit()
        }}
      >
        <h2>{title}</h2>
        {sentTo ? (
          <>
            <p role="status" data-testid="send-to-done">
              Envoyé à {chosen?.name}.
            </p>
            <a className="button" href={`/messagerie#${sentTo}`} onClick={onClose}>
              Ouvrir la conversation
            </a>
          </>
        ) : (
          <>
            {children}
            <SearchBox
              label="Chercher une conversation"
              value={query}
              onChange={setQuery}
              testId="send-to-search"
            />
            <ul className="people-choice">
              {overview && shown.length === 0 && (
                <li className="discreet">Aucune conversation à ce nom.</li>
              )}
              {shown.map((target) => (
                <li key={target.key}>
                  <label className="check">
                    <input
                      type="radio"
                      name="send-to-target"
                      checked={chosen?.key === target.key}
                      onChange={() => setChosen(target)}
                    />
                    <span>
                      {target.name} <small className="discreet">{target.where}</small>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
            {withText && (
              <label>
                Message (facultatif)
                <input
                  name="send-to-text"
                  maxLength={1000}
                  value={text}
                  onChange={(event) => setText(event.target.value)}
                />
              </label>
            )}
            {failure && (
              <p className="notice" role="alert">
                {failure}
              </p>
            )}
            <FormFoot
              outcome={chosen ? `Pour ${chosen.name}.` : 'Choisissez une conversation.'}
              submit="Envoyer"
              busy={busy}
              missing={!chosen && 'Choisissez une conversation.'}
              testId="send-to-send"
            />
          </>
        )}
      </form>
    </Dialog>
  )
}
