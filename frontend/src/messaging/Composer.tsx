import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type KeyboardEvent,
} from 'react'

import { ApiError, FILE_ACCEPT } from '../api'
import Icon from '../components/Icon'
import { matches } from '../search'
import {
  uploadAttachment,
  type Attachment,
  type Call,
  type Contact,
  type Message,
  type Priority,
} from './api'
import { formatDate } from './dates'
import { PRIORITY_LABELS } from './priority'
import { fullName } from './names'
import { Face } from './people'
import { CALL_HELP, CALLS, decodeMentions, encodeMentions } from './mentions'
import When from './When'

const MAX_FILES = 10
const TYPING_EVERY = 4000
const NEXT: Record<Priority, Priority> = {
  normal: 'important',
  important: 'urgent',
  urgent: 'normal',
}

// Texte commencé puis laissé : gardé tant que la page est ouverte, jamais écrit sur l'appareil.
const drafts = new Map<string, { text: string; called: Map<string, string> }>()

function uploadFailure(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 413) return 'Fichier trop lourd.'
    if (error.reason) return error.reason
  }
  return "Le fichier n'est pas parti. Réessayez."
}

/** Champ de saisie d'une conversation : texte, mentions, fichiers, réponse et correction. */
export default function Composer({
  conversation,
  mentionable,
  calls,
  nameOf,
  replyTo,
  editing,
  onCancel,
  onSend,
  onTyping,
  onPoll,
  onSchedule,
  placeholder = 'Écrire un message',
  focused = false,
}: {
  conversation: string
  mentionable: Contact[]
  /** Mentions de tous permises ici. */
  calls: Call[]
  nameOf: (id: string) => string
  replyTo: Message | null
  editing: Message | null
  onCancel: () => void
  /** Vrai si le message est enregistré : le champ se vide. */
  onSend: (body: string, files: string[], priority: Priority) => Promise<boolean>
  onTyping: () => void
  /** Ouvre un nouveau sondage ; absent dans un fil. */
  onPoll?: () => void
  onSchedule: (body: string, priority: Priority, at: Date) => Promise<unknown>
  placeholder?: string
  /** Prend le curseur en s'ouvrant. */
  focused?: boolean
}) {
  const initial = editing
    ? decodeMentions(editing.body ?? '', nameOf)
    : (drafts.get(conversation) ?? { text: '', called: new Map<string, string>() })
  const [text, setText] = useState(initial.text)
  const called = useRef(initial.called)
  const [files, setFiles] = useState<Attachment[]>([])
  const [uploading, setUploading] = useState(0)
  const [failure, setFailure] = useState<string | null>(null)
  const [priority, setPriority] = useState<Priority>('normal')
  const [sending, setSending] = useState(false)
  const [timing, setTiming] = useState(false)
  const [planned, setPlanned] = useState<string | null>(null)
  const [caret, setCaret] = useState(0)
  const [choice, setChoice] = useState(0)
  const field = useRef<HTMLTextAreaElement>(null)
  const picker = useRef<HTMLInputElement>(null)
  const typedAt = useRef(0)
  const selection = useRef<[number, number] | null>(null)

  useEffect(() => {
    if (!editing) drafts.set(conversation, { text, called: called.current })
  }, [conversation, editing, text])

  useEffect(() => {
    if (replyTo || editing || focused) field.current?.focus()
  }, [replyTo, editing, focused])

  // Le curseur se place avec le texte, avant la prochaine touche.
  useLayoutEffect(() => {
    if (!selection.current) return
    field.current?.focus()
    field.current?.setSelectionRange(...selection.current)
    selection.current = null
  }, [text])

  // Le champ grandit avec le texte.
  useEffect(() => {
    const area = field.current
    if (!area) return
    area.style.height = 'auto'
    area.style.height = `${Math.min(area.scrollHeight + 2, 180)}px`
  }, [text])

  const asked = /(?:^|\s)@([\p{L}\p{M}'’-]*(?: [\p{L}\p{M}'’-]*)?)$/u.exec(
    text.slice(0, caret),
  )?.[1]
  const suggestions: { id: string; name: string; person?: Contact }[] =
    asked === undefined
      ? []
      : [
          ...calls.map((c) => ({ id: c, name: CALLS[c] })),
          ...mentionable.map((person) => ({ id: person.id, name: fullName(person), person })),
        ]
          .filter((s) => matches(asked, s.name) && !text.includes(`@${s.name}`))
          .slice(0, 6)

  function mention({ id, name }: { id: string; name: string }) {
    const start = caret - (asked?.length ?? 0)
    called.current.set(name, id)
    setText(`${text.slice(0, start)}${name} ${text.slice(caret)}`)
    moveTo(start + name.length + 1)
  }

  /** « @ » : ouvre la liste sans chercher la touche. */
  function callSomeone() {
    const before = text.slice(0, caret)
    const added = /(^|\s)$/.test(before) ? '@' : ' @'
    setText(before + added + text.slice(caret))
    moveTo(caret + added.length)
  }

  function moveTo(position: number, end = position) {
    setCaret(end)
    selection.current = [position, end]
  }

  function wrap(mark: string) {
    const area = field.current
    if (!area) return
    const { selectionStart: from, selectionEnd: to } = area
    setText(text.slice(0, from) + mark + text.slice(from, to) + mark + text.slice(to))
    moveTo(from + mark.length, to + mark.length)
  }

  function list() {
    const area = field.current
    if (!area) return
    const from = text.lastIndexOf('\n', area.selectionStart - 1) + 1
    const chosen = text.slice(from, area.selectionEnd)
    const marked = chosen
      .split('\n')
      .map((line) => `- ${line}`)
      .join('\n')
    setText(text.slice(0, from) + marked + text.slice(area.selectionEnd))
    moveTo(from + marked.length)
  }

  async function attach(chosen: File[]) {
    setFailure(null)
    const kept = chosen.slice(0, MAX_FILES - files.length)
    if (kept.length < chosen.length) setFailure(`${MAX_FILES} fichiers au plus par message.`)
    setUploading((n) => n + kept.length)
    for (const file of kept) {
      try {
        const sent = await uploadAttachment(file)
        setFiles((before) => [...before, sent])
      } catch (error) {
        setFailure(`${file.name} : ${uploadFailure(error)}`)
      } finally {
        setUploading((n) => n - 1)
      }
    }
  }

  async function submit() {
    if (sending || uploading > 0 || (!text.trim() && files.length === 0)) return
    setSending(true)
    const ok = await onSend(
      encodeMentions(text, called.current, calls),
      files.map((f) => f.id),
      priority,
    )
    setSending(false)
    if (!ok) return
    empty()
  }

  function empty() {
    setText('')
    setFiles([])
    setPriority('normal')
    setFailure(null)
    called.current = new Map()
    field.current?.focus()
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.nativeEvent.isComposing) return
    if (suggestions.length > 0) {
      const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
      if (step) {
        event.preventDefault()
        setChoice((choice + step + suggestions.length) % suggestions.length)
        return
      }
      const picked = suggestions[Math.min(choice, suggestions.length - 1)]
      if ((event.key === 'Enter' || event.key === 'Tab') && picked) {
        event.preventDefault()
        mention(picked)
        return
      }
    }
    if (event.key === 'Escape' && (replyTo || editing)) onCancel()
    // Au téléphone, « Entrée » va à la ligne : on envoie avec le bouton.
    if (event.key === 'Enter' && !event.shiftKey && matchMedia('(pointer: fine)').matches) {
      event.preventDefault()
      void submit()
    }
  }

  function onPaste(event: ClipboardEvent) {
    const pasted = [...event.clipboardData.files]
    if (pasted.length === 0 || editing) return
    event.preventDefault()
    void attach(pasted)
  }

  return (
    <>
      <form
        className="composer"
        data-testid="composer"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        {failure && (
          <p className="composer-failure" role="alert">
            {failure}
          </p>
        )}
        {planned && !text && (
          <p className="composer-planned" role="status" data-testid="planned">
            Message prévu : {planned}. Il est dans « À venir ».
          </p>
        )}
        {(replyTo ?? editing) && (
          <div className="composer-context">
            <p>
              <strong>
                {editing ? 'Modifier le message' : `Répondre à ${nameOf(replyTo?.author_id ?? '')}`}
              </strong>
              {replyTo && (
                <span>{decodeMentions(replyTo.body ?? '', nameOf).text || 'Fichier'}</span>
              )}
            </p>
            <button type="button" className="icon-button" aria-label="Annuler" onClick={onCancel}>
              <Icon name="close" />
            </button>
          </div>
        )}
        {priority !== 'normal' && (
          <p className="composer-priority" role="status">
            <span className={priority === 'urgent' ? 'pill ko' : 'pill attente'}>
              {PRIORITY_LABELS[priority]}
            </span>
            Une conversation en sourdine reste silencieuse.
          </p>
        )}
        {suggestions.length > 0 && (
          <ul className="mention-list" id="mention-list" role="listbox" aria-label="Mentionner">
            {suggestions.map((s, n) => (
              <li
                key={s.id}
                id={`mention-${s.id}`}
                role="option"
                aria-selected={n === choice}
                data-testid="mention-option"
                onPointerDown={(event) => {
                  event.preventDefault()
                  mention(s)
                }}
              >
                {s.person ? (
                  <Face person={s.person} />
                ) : (
                  <span className="portrait neutral" aria-hidden>
                    <Icon name="people" />
                  </span>
                )}
                <span>
                  {s.person ? s.name : `@${s.name}`}
                  {s.id in CALL_HELP && <small>{CALL_HELP[s.id as Call]}</small>}
                </span>
              </li>
            ))}
          </ul>
        )}
        {(files.length > 0 || uploading > 0) && (
          <ul className="composer-files">
            {files.map((file) => (
              <li key={file.id} data-testid="pending-file">
                <span>{file.name}</span>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Retirer ${file.name}`}
                  onClick={() => setFiles(files.filter((f) => f.id !== file.id))}
                >
                  <Icon name="close" />
                </button>
              </li>
            ))}
            {uploading > 0 && <li role="status">Envoi du fichier…</li>}
          </ul>
        )}
        <textarea
          ref={field}
          rows={1}
          maxLength={4000}
          value={text}
          aria-label="Votre message"
          placeholder={placeholder}
          aria-controls={suggestions.length > 0 ? 'mention-list' : undefined}
          onChange={(event) => {
            setText(event.target.value)
            setCaret(event.target.selectionStart)
            setChoice(0)
            if (!editing && Date.now() - typedAt.current > TYPING_EVERY) {
              typedAt.current = Date.now()
              onTyping()
            }
          }}
          onSelect={(event) => setCaret(event.currentTarget.selectionStart)}
          onKeyDown={onKeyDown}
          onPaste={onPaste}
          data-testid="message-field"
        />
        <div className="composer-tools">
          {!editing && (
            <>
              <button
                type="button"
                className="icon-button"
                aria-label="Joindre un fichier"
                onClick={() => picker.current?.click()}
              >
                <Icon name="clip" />
              </button>
              <input
                ref={picker}
                type="file"
                multiple
                hidden
                accept={FILE_ACCEPT}
                onChange={(event) => {
                  void attach([...(event.target.files ?? [])])
                  event.target.value = ''
                }}
                data-testid="message-files"
              />
            </>
          )}
          {!editing && (
            <button
              type="button"
              className="icon-button"
              aria-label={`Priorité : ${priority === 'normal' ? 'normale' : PRIORITY_LABELS[priority].toLowerCase()}`}
              title="Message important, puis urgent"
              aria-pressed={priority !== 'normal'}
              onClick={() => setPriority(NEXT[priority])}
              data-testid="message-priority-toggle"
            >
              <Icon name="alert" />
            </button>
          )}
          {(calls.length > 0 || mentionable.length > 0) && (
            <button
              type="button"
              className="icon-button"
              aria-label="Mentionner quelqu'un"
              title="Mentionner quelqu'un"
              onClick={callSomeone}
              data-testid="open-mentions"
            >
              <span aria-hidden>@</span>
            </button>
          )}
          {!editing && onPoll && (
            <button
              type="button"
              className="icon-button"
              aria-label="Nouveau sondage"
              title="Nouveau sondage"
              onClick={onPoll}
              data-testid="open-poll"
            >
              <Icon name="poll" />
            </button>
          )}
          <button
            type="button"
            className="icon-button"
            aria-label="Gras"
            onClick={() => wrap('**')}
          >
            <strong aria-hidden>G</strong>
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="Italique"
            onClick={() => wrap('*')}
          >
            <em aria-hidden>I</em>
          </button>
          <button type="button" className="icon-button" aria-label="Liste" onClick={list}>
            <Icon name="list" />
          </button>
          {/* Un texte seul : ni fichier, ni réponse citée. */}
          {!editing && !replyTo && files.length === 0 && uploading === 0 && text.trim() && (
            <button
              type="button"
              className="icon-button later"
              aria-label="Envoyer plus tard"
              title="Envoyer plus tard"
              onClick={() => setTiming(true)}
              data-testid="message-later"
            >
              <Icon name="clock" />
            </button>
          )}
          <button
            type="submit"
            className="button"
            disabled={sending || uploading > 0 || (!text.trim() && files.length === 0)}
            data-testid="message-send"
          >
            <Icon name="send" />
            <span className={editing ? undefined : 'send-label'}>
              {editing ? 'Enregistrer' : 'Envoyer'}
            </span>
          </button>
        </div>
      </form>
      {timing && (
        <When
          title="Envoyer plus tard"
          help="À l'heure de votre appareil. Vous pourrez encore le changer ou l'annuler."
          submit="Prévoir l'envoi"
          testId="schedule"
          onClose={() => setTiming(false)}
          onChoose={async (at) => {
            await onSchedule(encodeMentions(text, called.current, calls), priority, at)
            setTiming(false)
            setPlanned(formatDate(at.toISOString()))
            empty()
          }}
        />
      )}
    </>
  )
}
