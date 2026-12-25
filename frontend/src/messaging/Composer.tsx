import { usePreferences } from './prefs'
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'

import { ApiError } from '../api'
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
import Attach, { type Join } from './Attach'
import { formatDate } from './dates'
import Editor, { type EditorHandle } from './Editor'
import Menu from './Menu'
import { PRIORITIES } from './priority'
import { fullName } from './names'
import { Face } from './people'
import { CALL_HELP, CALLS, decodeMentions, encodeMentions, excerptOf } from './mentions'
import When from './When'

const MAX_FILES = 10
const TYPING_EVERY = 4000
const MAX_LENGTH = 4000
/** Au clic à côté, les pastilles attendent que le bouton visé ait reçu le sien. */
const REST_AFTER = 250

// Texte commencé puis laissé : gardé tant que la page est ouverte, jamais écrit sur l'appareil.
type Draft = { text: string; called: Map<string, string> }
const drafts = new Map<string, Draft>()

function uploadFailure(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 413) return 'Fichier trop lourd.'
    if (error.reason) return error.reason
  }
  return "Le fichier n'est pas parti. Réessayez."
}

type Leaving = Draft & { files: Attachment[]; priority: Priority }

/** Barre d'écriture : au repos, une bulle et un bouton rond ; en écrivant, les outils au-dessus. */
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
  onSchedule,
  placeholder = 'Écrire un message',
  joins,
  onJoin,
}: {
  conversation: string
  mentionable: Contact[]
  /** Mentions de tous permises ici. */
  calls: Call[]
  nameOf: (id: string) => string
  replyTo: Message | null
  editing: Message | null
  onCancel: () => void
  /** Faux si le message n'est pas parti : il revient dans le champ. */
  onSend: (body: string, files: Attachment[], priority: Priority) => Promise<boolean>
  onTyping: () => void
  onSchedule: (body: string, priority: Priority, at: Date) => Promise<unknown>
  placeholder?: string
  /** Ce que le trombone propose en plus des fichiers de l'appareil. */
  joins: readonly Join[]
  onJoin: (join: Join) => void
}) {
  const initial = editing
    ? decodeMentions(editing.body ?? '', nameOf)
    : (drafts.get(conversation) ?? { text: '', called: new Map<string, string>() })
  const [text, setText] = useState(initial.text)
  const { enter_sends: enterSends } = usePreferences()
  const called = useRef(initial.called)
  const [files, setFiles] = useState<Attachment[]>([])
  const [uploading, setUploading] = useState(0)
  const [failure, setFailure] = useState<string | null>(null)
  const [priority, setPriority] = useState<Priority>('normal')
  const [sending, setSending] = useState(false)
  const [timing, setTiming] = useState(false)
  const [planned, setPlanned] = useState<string | null>(null)
  // Texte juste avant le curseur : une mention commencée se complète.
  const [before, setBefore] = useState<string | null>(null)
  const [formatting, setFormatting] = useState(false)
  const [choice, setChoice] = useState(0)
  const editor = useRef<EditorHandle>(null)
  const form = useRef<HTMLFormElement>(null)
  const typedAt = useRef(0)
  // Messages en train de partir, et ceux qui ne sont pas partis.
  const outbox = useRef(0)
  const returned = useRef<Leaving[]>([])
  // Le champ, ou un de ses outils, est utilisé.
  const [active, setActive] = useState(false)
  const resting = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(resting.current), [])

  useEffect(() => {
    if (!editing) drafts.set(conversation, { text, called: called.current })
  }, [conversation, editing, text])

  useEffect(() => {
    if (replyTo || editing) editor.current?.focus()
  }, [replyTo, editing])

  const asked = /(?:^|\s)@([\p{L}\p{M}'’-]*(?: [\p{L}\p{M}'’-]*)?)$/u.exec(before ?? '')?.[1]
  const suggestions: { id: string; name: string; person?: Contact }[] =
    asked === undefined
      ? []
      : [
          ...calls.map((c) => ({ id: c, name: CALLS[c] })),
          ...mentionable.map((person) => ({ id: person.id, name: fullName(person), person })),
        ]
          .filter((s) => matches(asked, s.name) && !text.includes(`@${s.name}`))
          .slice(0, 6)

  const picked = suggestions[Math.min(choice, suggestions.length - 1)]

  function mention({ id, name }: { id: string; name: string }) {
    called.current.set(name, id)
    editor.current?.write(`${name} `, asked?.length)
  }

  /** « @ » : ouvre la liste sans chercher la touche. */
  function callSomeone() {
    editor.current?.write(/(^|\s)$/.test(before ?? '') ? '@' : ' @')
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
        setFailure(`${file.name} : ${uploadFailure(error)}`)
      } finally {
        setUploading((n) => n - 1)
      }
    }
  }

  const extra = text.length - MAX_LENGTH
  const ready =
    !(editing && sending) &&
    uploading === 0 &&
    extra <= 0 &&
    (text.trim() !== '' || files.length > 0)

  async function submit() {
    if (!ready) return
    if (editing) setSending(true)
    outbox.current += 1
    const sent = { text, files, priority, called: called.current }
    const going = onSend(encodeMentions(text, called.current, calls), files, priority)
    // Vidé dès l'envoi : ce qu'on écrit pendant qu'il part est le message suivant.
    if (!editing) empty()
    const ok = await going
    setSending(false)
    outbox.current -= 1
    if (!ok && !editing) returned.current.push(sent)
    // Plusieurs messages pas partis reviennent ensemble, dans l'ordre où ils ont été écrits.
    if (outbox.current === 0) for (const one of returned.current.splice(0).reverse()) giveBack(one)
  }

  /** Pas parti : rien n'est perdu, ni ce message, ni ce qui a été écrit depuis. */
  function giveBack(sent: Leaving) {
    if (!editor.current) {
      // La conversation a été quittée entre-temps : il attend dans son brouillon.
      const since = drafts.get(conversation)
      drafts.set(conversation, {
        text: [sent.text, since?.text].filter(Boolean).join('\n'),
        called: new Map([...sent.called, ...(since?.called ?? [])]),
      })
      return
    }
    called.current = new Map([...sent.called, ...called.current])
    editor.current.restore(sent.text)
    setFiles((since) => [...sent.files, ...since])
    setPriority((since) => (since === 'normal' ? sent.priority : since))
  }

  function empty() {
    editor.current?.clear()
    setFiles([])
    setPriority('normal')
    setFailure(null)
    called.current = new Map()
    editor.current?.focus()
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
      if ((event.key === 'Enter' || event.key === 'Tab') && picked) {
        event.preventDefault()
        mention(picked)
        return
      }
    }
    if (event.key === 'Escape' && (replyTo || editing)) onCancel()
    // Au téléphone, « Entrée » va à la ligne : on envoie avec le bouton. Avec un clavier, au choix.
    const sends =
      event.ctrlKey ||
      event.metaKey ||
      (enterSends && !event.shiftKey && matchMedia('(pointer: fine)').matches)
    if (event.key === 'Enter' && sends) {
      event.preventDefault()
      void submit()
    }
  }

  // Un fichier déposé n'importe où dans la conversation se joint. L'éditeur traite les siens.
  const takeFiles = useRef(attach)
  useEffect(() => {
    takeFiles.current = attach
  })
  useEffect(() => {
    const area = form.current?.closest<HTMLElement>('.thread')
    if (!area || editing) return
    const carries = (event: DragEvent) => event.dataTransfer?.types.includes('Files') ?? false
    const over = (event: DragEvent) => {
      if (!carries(event)) return
      event.preventDefault()
      area.dataset.drop = 'true'
    }
    const leave = (event: DragEvent) => {
      if (!area.contains(event.relatedTarget as Node | null)) delete area.dataset.drop
    }
    const drop = (event: DragEvent) => {
      delete area.dataset.drop
      if (!carries(event) || event.defaultPrevented) return
      event.preventDefault()
      void takeFiles.current([...(event.dataTransfer?.files ?? [])])
    }
    area.addEventListener('dragover', over)
    area.addEventListener('dragleave', leave)
    area.addEventListener('drop', drop)
    return () => {
      delete area.dataset.drop
      area.removeEventListener('dragover', over)
      area.removeEventListener('dragleave', leave)
      area.removeEventListener('drop', drop)
    }
  }, [editing])

  // Un texte seul se prévoit : ni fichier, ni réponse citée.
  const plannable =
    !editing &&
    !replyTo &&
    files.length === 0 &&
    uploading === 0 &&
    text.trim() !== '' &&
    extra <= 0
  const writing = active || text !== '' || priority !== 'normal' || !!replyTo

  return (
    <>
      <form
        ref={form}
        className="composer"
        data-testid="composer"
        onFocus={(event) => {
          window.clearTimeout(resting.current)
          if (event.target.closest('.composer-field .editor, .composer-pills')) setActive(true)
        }}
        onBlur={(event) => {
          if (event.currentTarget.contains(event.relatedTarget)) return
          resting.current = window.setTimeout(() => setActive(false), REST_AFTER)
        }}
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
            Message prévu : {planned}. Il est dans « À venir ».
          </p>
        )}
        {(replyTo ?? editing) && (
          <div className="composer-context">
            <p className="message-reply">
              <strong>{editing ? 'Modifier le message' : nameOf(replyTo?.author_id ?? '')}</strong>
              <span>{excerptOf((replyTo ?? editing)?.body ?? '', nameOf) || 'Fichier'}</span>
            </p>
            <button
              type="button"
              className="icon-button"
              aria-label={editing ? 'Ne plus modifier' : 'Annuler la réponse'}
              onClick={onCancel}
              data-testid="composer-cancel"
            >
              <Icon name="close" />
            </button>
          </div>
        )}
        {suggestions.length > 0 && (
          <ul className="mention-list" id="mention-list" role="listbox" aria-label="Mentionner">
            {suggestions.map((s) => (
              <li
                key={s.id}
                id={`mention-${s.id}`}
                role="option"
                aria-selected={s === picked}
                data-testid="mention-option"
                // Le curseur reste dans le texte.
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => mention(s)}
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
        {extra > 0 && (
          <p className="composer-failure" role="status">
            Message trop long : {extra} {extra > 1 ? 'caractères' : 'caractère'} de trop.
          </p>
        )}
        {writing && (
          <div className="composer-pills" data-testid="composer-pills">
            <button
              type="button"
              aria-pressed={formatting}
              // Le curseur reste dans le texte, et le clavier du téléphone ouvert.
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => setFormatting(!formatting)}
              data-testid="open-format"
            >
              <span className="letters" aria-hidden>
                Aa
              </span>
              Mise en forme
            </button>
            {(calls.length > 0 || mentionable.length > 0) && (
              <button
                type="button"
                onMouseDown={(event) => event.preventDefault()}
                onClick={callSomeone}
                data-testid="open-mentions"
              >
                <b aria-hidden>@</b> Mention
              </button>
            )}
            {!editing && (
              <Menu
                label={`Priorité du message : ${PRIORITIES[priority].label}`}
                title="Priorité du message"
                className={`priority-button ${priority}`}
                entries={(Object.keys(PRIORITIES) as Priority[]).map((key) => ({
                  key,
                  ...PRIORITIES[key],
                  mark: <span className={`priority-dot ${key}`} aria-hidden />,
                  checked: key === priority,
                  onChoose: () => {
                    setPriority(key)
                    editor.current?.focus()
                  },
                }))}
                note="Important et Urgent se voient aussi dans l'Activité et sur la notification. Une conversation en sourdine reste silencieuse."
                testId="message-priority-choice"
              >
                <b aria-hidden>!</b> {PRIORITIES[priority].label}
              </Menu>
            )}
            {plannable && (
              <button type="button" onClick={() => setTiming(true)} data-testid="send-later">
                <Icon name="clock" /> Plus tard
              </button>
            )}
          </div>
        )}
        <div className="composer-row">
          <div className="composer-field">
            <Editor
              ref={editor}
              initial={initial.text}
              label="Votre message"
              placeholder={placeholder}
              formatting={formatting && writing}
              suggestions={suggestions.length > 0 ? 'mention-list' : undefined}
              active={picked && `mention-${picked.id}`}
              testId="message-field"
              onChange={(next) => {
                setText(next)
                setChoice(0)
                if (next && !editing && Date.now() - typedAt.current > TYPING_EVERY) {
                  typedAt.current = Date.now()
                  onTyping()
                }
              }}
              onCaret={setBefore}
              onKeyDown={onKeyDown}
              onFiles={(dropped) => !editing && void attach(dropped)}
            />
            {!editing && (
              <Attach joins={joins} onFiles={(chosen) => void attach(chosen)} onJoin={onJoin} />
            )}
          </div>
          <button
            type="submit"
            className="composer-send"
            disabled={!ready}
            aria-label={editing ? 'Enregistrer' : 'Envoyer'}
            title={editing ? 'Enregistrer' : 'Envoyer'}
            data-testid="message-send"
          >
            <Icon name={editing ? 'check' : 'send'} />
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
