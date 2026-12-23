import { usePreferences } from './prefs'
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'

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
import Editor, { type EditorHandle } from './Editor'
import Menu, { type MenuEntry } from './Menu'
import { PRIORITIES } from './priority'
import { fullName } from './names'
import { Face } from './people'
import { CALL_HELP, CALLS, decodeMentions, encodeMentions, excerptOf } from './mentions'
import When from './When'

const MAX_FILES = 10
const TYPING_EVERY = 4000
const MAX_LENGTH = 4000
const MAX_TITLE = 120

// Texte commencé puis laissé : gardé tant que la page est ouverte, jamais écrit sur l'appareil.
type Draft = { text: string; called: Map<string, string>; title: string | null }
const drafts = new Map<string, Draft>()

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
  topics = false,
  focused = null,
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
  onSend: (body: string, files: string[], priority: Priority, title: string) => Promise<boolean>
  onTyping: () => void
  /** Ouvre un nouveau sondage ; absent dans un fil. */
  onPoll?: () => void
  onSchedule: (body: string, priority: Priority, at: Date) => Promise<unknown>
  placeholder?: string
  /** Canal : un message peut ouvrir un sujet avec titre. */
  topics?: boolean
  /** Prend le curseur, à chaque nouvelle demande. */
  focused?: object | null
}) {
  const initial = editing
    ? { ...decodeMentions(editing.body ?? '', nameOf), title: editing.title }
    : (drafts.get(conversation) ?? { text: '', called: new Map<string, string>(), title: null })
  const [text, setText] = useState(initial.text)
  const { enter_sends: enterSends } = usePreferences()
  const called = useRef(initial.called)
  // Vide : le champ attend son titre ; null : un message simple.
  const [title, setTitle] = useState(initial.title)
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
  const picker = useRef<HTMLInputElement>(null)
  const subject = useRef<HTMLInputElement>(null)
  const typedAt = useRef(0)

  useEffect(() => {
    if (!editing) drafts.set(conversation, { text, called: called.current, title })
  }, [conversation, editing, text, title])

  useEffect(() => {
    if (replyTo || editing || focused) editor.current?.focus()
  }, [replyTo, editing, focused])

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
        setFailure(`${file.name} : ${uploadFailure(error)}`)
      } finally {
        setUploading((n) => n - 1)
      }
    }
  }

  const extra = text.length - MAX_LENGTH
  const ready =
    !sending &&
    uploading === 0 &&
    extra <= 0 &&
    (text.trim() !== '' || files.length > 0) &&
    title?.trim() !== ''

  async function submit() {
    if (!ready) return
    setSending(true)
    const sent = { text, files, priority, title, called: called.current }
    const going = onSend(
      encodeMentions(text, called.current, calls),
      files.map((f) => f.id),
      priority,
      title?.trim() ?? '',
    )
    // Vidé dès l'envoi : ce qu'on écrit pendant qu'il part est le message suivant.
    if (!editing) empty()
    const ok = await going
    setSending(false)
    if (!ok && !editing) giveBack(sent)
  }

  /** Pas parti : rien n'est perdu, ni ce message, ni ce qui a été écrit depuis. */
  function giveBack(sent: Draft & { files: Attachment[]; priority: Priority }) {
    if (!editor.current) {
      // La conversation a été quittée entre-temps : il attend dans son brouillon.
      const since = drafts.get(conversation)
      drafts.set(conversation, {
        text: [sent.text, since?.text].filter(Boolean).join('\n'),
        called: new Map([...sent.called, ...(since?.called ?? [])]),
        title: since?.title ?? sent.title,
      })
      return
    }
    called.current = new Map([...sent.called, ...called.current])
    editor.current.restore(sent.text)
    setFiles((since) => [...sent.files, ...since])
    setTitle((since) => since ?? sent.title)
    setPriority((since) => (since === 'normal' ? sent.priority : since))
  }

  function empty() {
    editor.current?.clear()
    setFiles([])
    setTitle(null)
    setPriority('normal')
    setFailure(null)
    called.current = new Map()
    editor.current?.focus()
  }

  function toggleTitle() {
    if (title !== null) {
      setTitle(null)
      editor.current?.focus()
      return
    }
    setTitle('')
    // Une fois le champ affiché.
    requestAnimationFrame(() => subject.current?.focus())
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

  const more: MenuEntry[] = []
  if (onPoll)
    more.push({
      key: 'poll',
      label: 'Sondage',
      help: 'Poser une question avec plusieurs réponses.',
      mark: <Icon name="poll" />,
      onChoose: onPoll,
    })
  // Un texte seul : ni fichier, ni réponse citée, ni titre.
  const alone = !replyTo && files.length === 0 && uploading === 0 && title === null
  more.push({
    key: 'later',
    label: 'Envoyer plus tard',
    help: !alone
      ? 'Pour un texte seul, sans fichier, titre ni réponse citée.'
      : text.trim()
        ? "Choisir le jour et l'heure d'envoi."
        : "Écrivez d'abord votre message.",
    mark: <Icon name="clock" />,
    disabled: !alone || !text.trim() || extra > 0,
    onChoose: () => setTiming(true),
  })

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
              {replyTo && <span>{excerptOf(replyTo.body ?? '', nameOf) || 'Fichier'}</span>}
            </p>
            <button type="button" className="icon-button" aria-label="Annuler" onClick={onCancel}>
              <Icon name="close" />
            </button>
          </div>
        )}
        {priority !== 'normal' && (
          <p className="composer-priority" data-priority={priority} data-testid="priority-banner">
            <span role="status">
              <b aria-hidden>!</b> Ce message sera marqué {PRIORITIES[priority].label}
            </span>
            <button
              type="button"
              onClick={() => {
                setPriority('normal')
                editor.current?.focus()
              }}
              data-testid="priority-remove"
            >
              Retirer <Icon name="close" />
            </button>
          </p>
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
        {title !== null && (
          <input
            ref={subject}
            className="topic-title"
            value={title}
            maxLength={MAX_TITLE}
            placeholder="Titre du sujet"
            aria-label="Titre du sujet"
            autoComplete="off"
            onChange={(event) => setTitle(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || event.nativeEvent.isComposing) return
              event.preventDefault()
              editor.current?.focus()
            }}
            data-testid="topic-title"
          />
        )}
        <Editor
          ref={editor}
          initial={initial.text}
          label="Votre message"
          placeholder={title === null ? placeholder : 'Écrivez le sujet…'}
          formatting={formatting}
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
        {extra > 0 && (
          <p className="composer-failure" role="status">
            Message trop long : {extra} {extra > 1 ? 'caractères' : 'caractère'} de trop.
          </p>
        )}
        <div className="composer-tools">
          {!editing && (
            <>
              <button
                type="button"
                className="icon-button"
                aria-label="Joindre un fichier"
                title="Joindre un fichier"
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
          <button
            type="button"
            className="icon-button"
            aria-label="Mise en forme"
            title="Mise en forme"
            aria-pressed={formatting}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => setFormatting(!formatting)}
            data-testid="open-format"
          >
            <span className="letters" aria-hidden>
              Aa
            </span>
          </button>
          {topics && (
            <button
              type="button"
              className="title-button"
              aria-label={title === null ? 'Ajouter un titre' : 'Retirer le titre'}
              title={title === null ? 'Ajouter un titre' : 'Retirer le titre'}
              aria-pressed={title !== null}
              onClick={toggleTitle}
              data-testid="add-title"
            >
              <Icon name="documents" />
              <span>{title === null ? 'Ajouter un titre' : 'Sujet avec titre'}</span>
              {title !== null && <Icon name="close" />}
            </button>
          )}
          {!editing && (
            <>
              <Menu
                label="Plus d'actions"
                title="Plus d'actions"
                className="icon-button"
                entries={more}
                testId="message-plus"
              >
                <Icon name="plus" />
              </Menu>
              <Menu
                label={`Priorité du message : ${PRIORITIES[priority].label}`}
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
                <b aria-hidden>!</b> {PRIORITIES[priority].label} <Icon name="chevron" />
              </Menu>
            </>
          )}
          <button type="submit" className="button" disabled={!ready} data-testid="message-send">
            <Icon name="send" />
            <span className={editing ? undefined : 'send-label'}>
              {editing
                ? 'Enregistrer'
                : sending
                  ? 'Envoi…'
                  : title === null
                    ? 'Envoyer'
                    : 'Publier'}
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
