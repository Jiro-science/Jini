import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import Icon, { type IconName } from '../components/Icon'
import ReasonForm from '../components/ReasonForm'
import {
  closePoll,
  deleteMessage,
  editMessage,
  fetchDetail,
  fetchMessages,
  forwardMessage,
  markRead,
  pinMessage,
  react,
  reportMessage,
  remindMessage,
  saveMessage,
  scheduleMessage,
  sayTyping,
  sendMessage,
  votePoll,
  type Contact,
  type Detail,
  type Line,
  type Message,
  type Overview,
  type Priority,
  type ReactionCode,
} from './api'
import AddPeople from './AddPeople'
import Composer from './Composer'
import { formatDate, formatDayTitle, formatWhen, sameDay } from './dates'
import DetailsPanel from './DetailsPanel'
import Files from './Files'
import { Budget, DepartmentVault, ToValidate } from './Tabs'
import When from './When'
import { useLive } from './live'
import MessageItem from './MessageItem'
import Replies from './Replies'
import { statusOf } from './names'
import SendTo from './SendTo'
import SharedHistory from './SharedHistory'
import { PersonFace } from './people'
import { REACTIONS } from './reactions'
import { withoutMarks } from './markup'
import { decodeMentions, summary } from './mentions'
import { NewPoll } from './Poll'

const TYPING_SHOWN = 6000
const SAME_BURST = 5 * 60_000
type View = 'talk' | 'documents' | 'pinned' | 'budget' | 'expenses'
const VIEWS: Record<View, string> = {
  talk: 'Discussion',
  documents: 'Documents',
  pinned: 'Épinglés',
  budget: 'Budget',
  expenses: 'À valider',
}
type RepliesByPost = ReadonlyMap<string, Message[]>

function merge(before: Message[], more: Message[]): Message[] {
  const all = new Map(before.map((m) => [m.id, m]))
  for (const m of more) all.set(m.id, m)
  return [...all.values()].sort((a, b) => a.seq - b.seq)
}

/** Ajoute des réponses sous leurs publications. */
function mergeReplies(before: RepliesByPost, more: Message[]): RepliesByPost {
  if (more.length === 0) return before
  const all = new Map(before)
  for (const m of more)
    if (m.thread_id) all.set(m.thread_id, merge(all.get(m.thread_id) ?? [], [m]))
  return all
}

function why(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return 'Trop de messages à la suite. Attendez une minute.'
    if (error.reason) return error.reason
  }
  return "Ce n'est pas passé. Vérifiez votre connexion, puis réessayez."
}

/** Premier message non lu, d'après le nombre annoncé par la liste. */
function firstUnread(messages: Message[], unread: number, me: string): string | null {
  let left = unread
  for (let i = messages.length - 1; i >= 0 && left > 0; i--) {
    const m = messages[i]
    if (!m || m.author_id === me || m.deleted) continue
    if (--left === 0) return m.id
  }
  return null
}

/** Une conversation ouverte ; un canal se présente en publications. Remontée à chaque changement
 * (`key`). */
export default function Thread({
  line,
  overview,
  people,
  nameOf,
  online,
  target,
  root,
  tools,
  onThread,
  onOpen,
  onBack,
  onChanged,
}: {
  line: Line
  overview: Overview
  people: ReadonlyMap<string, Contact>
  nameOf: (id: string) => string
  online: ReadonlySet<string>
  /** Message à montrer (recherche) ; sinon les derniers. */
  target: string | null
  /** Publication à montrer avec toutes ses réponses ; null : les derniers messages. */
  root: string | null
  /** Choix de l'affichage. */
  tools: ReactNode
  /** Ouvre une conversation qui vient d'être créée. */
  onOpen: (conversation: string) => void
  onThread: (root: string | null, message?: string | null) => void
  onBack: () => void
  onChanged: () => void
}) {
  const me = overview.me
  const posts = line.kind === 'channel'
  const [messages, setMessages] = useState<Message[] | null>(null)
  const [replies, setReplies] = useState<RepliesByPost>(new Map())
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set())
  // Publication sous laquelle on répond.
  const [answering, setAnswering] = useState<string | null>(null)
  const [more, setMore] = useState({ older: false, newer: false })
  const [detail, setDetail] = useState<Detail | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [divider, setDivider] = useState<string | null>(null)
  const [highlight, setHighlight] = useState<string | null>(null)
  const [reply, setReply] = useState<Message | null>(null)
  const [editing, setEditing] = useState<Message | null>(null)
  const [acting, setActing] = useState<Message | null>(null)
  const [step, setStep] = useState<'menu' | 'delete' | 'report'>('menu')
  const [forwarding, setForwarding] = useState<Message | null>(null)
  const [panel, setPanel] = useState(false)
  const [adding, setAdding] = useState(false)
  const [reading, setReading] = useState(false)
  const [polling, setPolling] = useState(false)
  const [reminding, setReminding] = useState<Message | null>(null)
  const [view, setView] = useState<View>('talk')
  const [typing, setTyping] = useState<ReadonlyMap<string, number>>(new Map())
  const scroller = useRef<HTMLDivElement>(null)
  // Où se placer après l'affichage : en bas, sur un message, ou garder la place.
  const place = useRef<
    { kind: 'bottom' } | { kind: 'message'; id: string } | { kind: 'keep'; height: number } | null
  >(null)
  const nearBottom = useRef(true)
  const unreadAtOpening = useRef(line.unread)
  const loading = useRef(false)
  // Arrivé pendant qu'on lit : il glisse en place. Le reste s'affiche sans mouvement.
  const [openedAt] = useState(Date.now)

  const load = useCallback(
    (where: { before?: number; after?: number; around?: string }, passive = false) =>
      fetchMessages(line.id, where, passive),
    [line.id],
  )

  /** Toutes les réponses d'une publication. */
  const loadReplies = useCallback(
    async (post: string) => {
      let found: Message[] = []
      for (let after = 1, newer = true; newer;) {
        const page = await fetchMessages(line.id, { thread: post, after }, true)
        found = merge(found, page.messages)
        after = page.messages.at(-1)?.seq ?? after
        newer = page.has_newer
      }
      setReplies((before) =>
        mergeReplies(
          before,
          found.filter((m) => m.id !== post),
        ),
      )
    },
    [line.id],
  )

  const loadDetail = useCallback(
    (passive = false) =>
      fetchDetail(line.id, passive)
        .then(setDetail)
        .catch(() => undefined),
    [line.id],
  )

  /** Les derniers messages, ou autour d'un message ; `post` : la publication dont il est une
   * réponse. */
  const show = useCallback(
    (id: string | null, post: string | null = null) => {
      const around = post ?? id
      return load(around ? { around } : {})
        .then((page) => (post ? loadReplies(post).then(() => page) : page))
        .then(
          (page) => {
            place.current = around ? { kind: 'message', id: id ?? around } : { kind: 'bottom' }
            setHighlight(id ?? post)
            setMessages(page.messages)
            setReplies((before) => mergeReplies(before, page.replies))
            setMore({ older: page.has_older, newer: page.has_newer })
            if (!around) setDivider(firstUnread(page.messages, unreadAtOpening.current, me))
            setFailure(null)
          },
          (error: unknown) =>
            setFailure(
              error instanceof ApiError && error.status === 404
                ? "Ce message n'est plus disponible."
                : why(error),
            ),
        )
    },
    [load, loadReplies, me],
  )

  useEffect(() => {
    void show(target, root)
  }, [show, target, root])
  useEffect(() => {
    void loadDetail()
  }, [loadDetail])

  // Lu : seulement si les derniers messages sont affichés et la page sous les yeux.
  const newest = messages?.at(-1)
  const readUpTo = more.newer ? undefined : newest?.seq
  const read = useRef(0)
  const sayRead = useCallback(() => {
    if (!readUpTo || view !== 'talk' || document.hidden || readUpTo <= read.current) return
    read.current = readUpTo
    void markRead(line.id, readUpTo, null).then(onChanged, () => undefined)
  }, [line.id, onChanged, readUpTo, view])
  useEffect(() => {
    sayRead()
    document.addEventListener('visibilitychange', sayRead)
    return () => document.removeEventListener('visibilitychange', sayRead)
  }, [sayRead])

  useLayoutEffect(() => {
    const area = scroller.current
    const wanted = place.current
    if (!area || !messages || !wanted) return
    place.current = null
    if (wanted.kind === 'bottom') area.scrollTop = area.scrollHeight
    else if (wanted.kind === 'keep') area.scrollTop += area.scrollHeight - wanted.height
    else document.getElementById(`message-${wanted.id}`)?.scrollIntoView({ block: 'center' })
  }, [messages, view])

  const catchUp = useCallback(async () => {
    if (!messages || more.newer) return
    // Un peu avant la fin : deux envois simultanés peuvent s'enregistrer dans le désordre.
    let after = messages.at(-10)?.seq ?? 0
    const known = messages.at(-1)?.seq ?? 0
    let found: Message[] = []
    for (let newer = true; newer;) {
      const page = await load({ after }, true)
      setReplies((before) => mergeReplies(before, page.replies))
      found = merge(found, page.messages)
      after = page.messages.at(-1)?.seq ?? after
      newer = page.has_newer
    }
    if (found.length === 0) return
    if (nearBottom.current && (found.at(-1)?.seq ?? 0) > known) place.current = { kind: 'bottom' }
    setMessages((before) => merge(before ?? [], found))
  }, [load, messages, more.newer])

  function stopTyping(id: string) {
    setTyping((before) => (before.has(id) ? without(before, id) : before))
  }

  /** La publication dont ce message affiché est une réponse. */
  function postOf(id: string): string | null {
    for (const [post, found] of replies) if (found.some((m) => m.id === id)) return post
    return null
  }

  async function reread(id: string, post = postOf(id)): Promise<void> {
    if (post) {
      const page = await fetchMessages(line.id, { around: id, thread: post }, true)
      // Seulement ce message : ses voisins ne sont peut-être pas affichés.
      setReplies((before) =>
        mergeReplies(
          before,
          page.messages.filter((m) => m.id === id),
        ),
      )
      return
    }
    if (!messages?.some((m) => m.id === id)) return
    const page = await load({ around: id }, true)
    setReplies((before) =>
      mergeReplies(
        before,
        page.replies.filter((m) => m.thread_id === id),
      ),
    )
    // Seulement les messages déjà affichés : pas de trou dans la suite.
    setMessages((before) => {
      const shown = new Set(before?.map((m) => m.id))
      return merge(
        before ?? [],
        page.messages.filter((m) => shown.has(m.id)),
      )
    })
  }

  function refreshShown(id: string) {
    reread(id).catch(() => undefined)
  }

  useLive(true, (event) => {
    if (event.kind === 'resync') {
      catchUp().catch(() => undefined)
      void loadDetail(true)
      return
    }
    if (event.conversation !== line.id) return
    if (event.kind === 'message' && event.thread) {
      // Une réponse : sa publication la montre, avec le nouveau compte.
      refreshShown(event.thread)
      void loadDetail(true)
    } else if (event.kind === 'message') {
      catchUp().catch(() => undefined)
      if (event.by) stopTyping(event.by)
    } else if (event.kind === 'changed' && event.message) {
      refreshShown(event.message)
      // Une réponse supprimée change aussi le compte de sa publication.
      const post = postOf(event.message)
      if (post) refreshShown(post)
      void loadDetail(true)
    } else if (event.kind === 'read' || event.kind === 'conversation') void loadDetail(true)
    else if (event.kind === 'typing' && event.by && event.by !== me) {
      const by = event.by
      setTyping((before) => new Map(before).set(by, Date.now()))
      window.setTimeout(() => {
        setTyping((before) =>
          Date.now() - (before.get(by) ?? 0) >= TYPING_SHOWN - 100 ? without(before, by) : before,
        )
      }, TYPING_SHOWN)
    }
  })

  async function page(where: 'before' | 'after') {
    const edge = where === 'before' ? messages?.[0] : messages?.at(-1)
    if (!edge || loading.current) return
    loading.current = true
    try {
      const found = await load({ [where]: edge.seq })
      if (where === 'before' && scroller.current)
        place.current = { kind: 'keep', height: scroller.current.scrollHeight }
      setMessages((before) => merge(before ?? [], found.messages))
      setReplies((before) => mergeReplies(before, found.replies))
      setMore((before) =>
        where === 'before'
          ? { ...before, older: found.has_older }
          : { ...before, newer: found.has_newer },
      )
    } catch (error) {
      setFailure(why(error))
    } finally {
      loading.current = false
    }
  }

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    setNotice(null)
    try {
      await action()
      return true
    } catch (error) {
      setFailure(why(error))
      return false
    }
  }

  function replace(message: Message) {
    if (message.thread_id) setReplies((before) => mergeReplies(before, [message]))
    else setMessages((before) => merge(before ?? [], [message]))
  }

  /** `post` : une réponse sous cette publication ; sinon un nouveau message. */
  function send(
    body: string,
    files: string[],
    priority: Priority,
    post: string | null,
  ): Promise<boolean> {
    return run(async () => {
      if (editing) {
        replace(await editMessage(editing.id, body))
        setEditing(null)
        return
      }
      const sent = await sendMessage(line.id, {
        body,
        reply_to: reply?.id ?? null,
        attachments: files,
        priority,
        thread_id: post,
      })
      setReply(null)
      if (post) {
        replace(sent)
        await reread(post)
        onChanged()
        return
      }
      setDivider(null)
      if (more.newer) await show(null)
      else {
        place.current = { kind: 'bottom' }
        replace(sent)
      }
      onChanged()
    })
  }

  function toggle(message: Message, reaction: ReactionCode, active: boolean) {
    void run(async () => {
      await react(message.id, reaction, active)
      await reread(message.id, message.thread_id)
    })
  }

  function openView(next: View) {
    if (next === 'talk' && view !== 'talk') place.current = { kind: 'bottom' }
    setView(next)
  }

  /** Montre un message de la discussion ; `post` : la publication dont il est une réponse. */
  function jump(id: string, post: string | null = null) {
    setPanel(false)
    const here = (post ? replies.get(post) : messages)?.some((m) => m.id === id)
    if (post) fold(post, false)
    if (view !== 'talk' || !here) {
      setView('talk')
      void show(id, post)
      return
    }
    setHighlight(id)
    document.getElementById(`message-${id}`)?.scrollIntoView({ block: 'center' })
  }

  function fold(post: string, closed: boolean) {
    setFolded((before) => {
      const next = new Set(before)
      if (closed) next.add(post)
      else next.delete(post)
      return next
    })
  }

  /** Dans un canal, on répond sous la publication ; ailleurs, en la citant. */
  function answer(message: Message) {
    setEditing(null)
    setReply(posts && !message.thread_id ? null : message)
    setAnswering(posts ? (message.thread_id ?? message.id) : null)
  }

  function act(message: Message) {
    setStep('menu')
    setActing(message)
  }

  const other = line.person_id ? people.get(line.person_id) : undefined
  const team = overview.teams.find((t) => t.id === line.team_id)
  const participants = detail?.participants ?? []
  const typists = [...typing.keys()].map(nameOf)
  const canWrite = detail?.can_write ?? false
  const waiting = detail?.threads.filter((m) => m.thread?.unread) ?? []
  const views: View[] = [
    'talk',
    'documents',
    'pinned',
    ...(detail?.department_id
      ? (['budget', 'expenses'] as const).filter((v) => detail.tabs.includes(v))
      : []),
  ]

  /** La saisie : un nouveau message, ou une réponse sous une publication. */
  function composer(post: string | null) {
    const inThis = (message: Message | null) =>
      (message?.thread_id ?? null) === post ? message : null
    const corrected = inThis(editing)
    return (
      <Composer
        key={corrected?.id ?? 'new'}
        conversation={post ? `${line.id}:${post}` : line.id}
        placeholder={
          post
            ? 'Répondre à ce message'
            : posts
              ? `Nouveau message dans ${line.name}`
              : other
                ? `Écrire à ${other.given_name}`
                : undefined
        }
        focused={post !== null}
        onPoll={post ? undefined : () => setPolling(true)}
        mentionable={participants.filter((id) => id !== me).flatMap((id) => people.get(id) ?? [])}
        calls={detail?.calls ?? []}
        nameOf={nameOf}
        replyTo={inThis(reply)}
        editing={corrected}
        onCancel={() => {
          setReply(null)
          setEditing(null)
        }}
        onSend={(body, files, priority) => send(body, files, priority, post)}
        onSchedule={(body, priority, at) =>
          scheduleMessage(line.id, { body, priority, thread_id: post }, at)
        }
        onTyping={() => void sayTyping(line.id).catch(() => undefined)}
      />
    )
  }

  const item = (message: Message, first: boolean) => (
    <MessageItem
      key={message.id}
      message={message}
      author={people.get(message.author_id)}
      people={people}
      me={me}
      first={first}
      fresh={new Date(message.at).getTime() > openedAt}
      dated={message.thread_id !== null}
      nameOf={nameOf}
      canAct={canWrite}
      highlighted={highlight === message.id}
      onReact={(reaction, active) => toggle(message, reaction, active)}
      onReply={() => answer(message)}
      onMore={() => act(message)}
      onJump={(id) => jump(id, message.thread_id)}
      onVote={(option) => void run(async () => replace(await votePoll(message.id, option)))}
      onClosePoll={() => void run(async () => replace(await closePoll(message.id)))}
    />
  )

  /** Une publication : le message, puis ses réponses dans le même cadre. */
  const publication = (message: Message) => {
    const under = replies.get(message.id) ?? []
    return (
      <li key={message.id} className="post" data-testid="post">
        <ol>{item(message, true)}</ol>
        <Replies
          post={message}
          replies={under}
          folded={folded.has(message.id)}
          canAct={canWrite && !message.deleted}
          answering={answering === message.id}
          composer={composer(message.id)}
          onFold={(closed) => fold(message.id, closed)}
          onAll={() => void run(() => loadReplies(message.id))}
          onRead={(seq) =>
            void markRead(line.id, seq, message.id).then(
              () => {
                refreshShown(message.id)
                void loadDetail(true)
                onChanged()
              },
              () => undefined,
            )
          }
          onAnswer={() => {
            setEditing(null)
            setReply(null)
            setAnswering(message.id)
          }}
        >
          {under.map((m) => item(m, true))}
        </Replies>
      </li>
    )
  }

  return (
    <section className="thread" aria-label={line.name} data-testid="thread">
      <header className="thread-head">
        <button
          type="button"
          className="icon-button thread-back"
          aria-label="Revenir aux conversations"
          onClick={onBack}
          data-testid="thread-back"
        >
          <Icon name="chevron" />
        </button>
        {line.kind === 'direct' && (
          <PersonFace person={other} online={online.has(line.person_id ?? '')} />
        )}
        <button
          type="button"
          className="thread-title"
          onClick={() => setPanel(true)}
          data-testid="thread-title"
        >
          <strong>
            {posts && <Icon name={line.private ? 'lock' : 'hash'} />}
            {line.name}
          </strong>
          <small>
            {line.kind === 'direct'
              ? (statusOf(other) ??
                (online.has(line.person_id ?? '') ? 'En ligne' : 'Conversation privée'))
              : [
                  team?.name,
                  line.private && 'canal privé',
                  participants.length > 0 &&
                    `${participants.length} ${participants.length > 1 ? 'personnes' : 'personne'}`,
                ]
                  .filter(Boolean)
                  .join(' · ')}
          </small>
        </button>
        {tools}
        {line.person_id && overview.can_create_group && (
          <button
            type="button"
            className="icon-button"
            aria-label="Ajouter des personnes"
            title="Ajouter des personnes"
            onClick={() => setAdding(true)}
            data-testid="open-add-people"
          >
            <Icon name="person-add" />
          </button>
        )}
        {line.private && detail?.can_change && canWrite && (
          <button
            type="button"
            className="icon-button"
            aria-label="Inviter dans ce canal"
            title="Inviter dans ce canal"
            onClick={() => setPanel(true)}
            data-testid="open-invite"
          >
            <Icon name="person-add" />
          </button>
        )}
        <button
          type="button"
          className="icon-button"
          aria-label="Détails de la conversation"
          onClick={() => setPanel(true)}
        >
          <Icon name="settings" />
        </button>
      </header>

      <nav className="thread-tabs" aria-label="Onglets de la conversation">
        {views.map((name) => (
          <button
            key={name}
            type="button"
            aria-current={name === view ? 'page' : undefined}
            onClick={() => openView(name)}
            data-testid={`tab-${name}`}
          >
            {VIEWS[name]}
          </button>
        ))}
      </nav>
      {view !== 'talk' && (
        <div key={view} className="thread-tab" data-testid={`tab-${view}-content`}>
          {view === 'documents' && (
            <>
              <Files
                conversation={line.id}
                nameOf={nameOf}
                onOpen={(file) => jump(file.message_id, file.thread_id)}
              />
              {detail?.department_id && detail.tabs.includes('documents') && (
                <DepartmentVault department={detail.department_id} />
              )}
            </>
          )}
          {view === 'pinned' && (
            <>
              <h2>Messages épinglés</h2>
              {detail?.pinned.length === 0 && (
                <p>Aucun message épinglé. Les actions d'un message permettent de l'épingler.</p>
              )}
              <ul className="pinned-list">
                {detail?.pinned.map((m) => (
                  <li key={m.id}>
                    <button
                      type="button"
                      onClick={() => jump(m.id, m.thread_id)}
                      data-testid="pinned-message"
                    >
                      <strong>{nameOf(m.author_id)}</strong> <small>{formatWhen(m.at)}</small>
                      <span>{summary(m, nameOf)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
          {view === 'budget' && detail?.department_id && (
            <Budget department={detail.department_id} />
          )}
          {view === 'expenses' && detail?.department_id && (
            <ToValidate department={detail.department_id} />
          )}
        </div>
      )}

      {view === 'talk' && line.private && (
        <p className="thread-private" data-testid="private-notice">
          <Icon name="lock" />
          Seuls les membres de ce canal le voient. Les propriétaires de l'équipe voient son nom, pas
          ses messages.
        </p>
      )}
      {detail?.shared && (
        <p className="thread-shared" data-testid="shared-notice">
          {nameOf(detail.shared.by)} a partagé l'historique de sa conversation avec{' '}
          {nameOf(detail.shared.other)}.{' '}
          <button type="button" onClick={() => setReading(true)} data-testid="open-shared">
            Relire
          </button>
        </p>
      )}

      {view === 'talk' && waiting.length > 0 && (
        <ul className="thread-waiting" aria-label="Nouveautés dans mes fils">
          {waiting.slice(0, 3).map((m) => (
            <li key={m.id}>
              <button type="button" onClick={() => onThread(m.id)} data-testid="waiting-thread">
                <Icon name="thread" />
                <span>Nouveau dans le fil « {summary(m, nameOf)} »</span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {view === 'talk' && (
        <>
          <div
            className="thread-messages"
            ref={scroller}
            tabIndex={0}
            role="log"
            aria-label="Messages"
            onScroll={(event) => {
              const area = event.currentTarget
              nearBottom.current = area.scrollHeight - area.scrollTop - area.clientHeight < 120
              if (area.scrollTop < 80 && more.older) void page('before')
            }}
          >
            {messages?.length === 0 && (
              <p className="thread-empty">
                {canWrite
                  ? `Écrivez le premier message de ${posts ? 'ce canal' : 'cette conversation'}.`
                  : 'Aucun message.'}
              </p>
            )}
            {more.older && (
              <button type="button" className="thread-more" onClick={() => void page('before')}>
                Messages plus anciens
              </button>
            )}
            <ol className={posts ? 'posts' : undefined}>
              {messages?.map((message, i) => {
                const before = messages[i - 1]
                const at = new Date(message.at)
                const newDay = !before || !sameDay(new Date(before.at), at)
                const first =
                  newDay ||
                  message.id === divider ||
                  before.author_id !== message.author_id ||
                  before.deleted ||
                  at.getTime() - new Date(before.at).getTime() > SAME_BURST
                return [
                  newDay && (
                    <li key={`day-${message.id}`} className="thread-day">
                      {formatDayTitle(message.at)}
                    </li>
                  ),
                  message.id === divider && (
                    <li key="new" className="thread-new" data-testid="new-messages">
                      Nouveaux messages
                    </li>
                  ),
                  posts ? publication(message) : item(message, first),
                ]
              })}
            </ol>
            {messages && !more.newer && !posts && (
              <Receipt
                messages={messages}
                detail={detail}
                me={me}
                nameOf={nameOf}
                direct={line.kind === 'direct'}
              />
            )}
            {more.newer && (
              <div className="thread-newer">
                <button type="button" onClick={() => void page('after')}>
                  Messages suivants
                </button>
                <button type="button" onClick={() => void show(null)}>
                  Aller aux derniers
                </button>
              </div>
            )}
          </div>

          <p className="thread-typing" aria-live="polite" data-testid="typing">
            {typists.length > 0 && (
              <span className="typing-dots" aria-hidden>
                <i />
                <i />
                <i />
              </span>
            )}
            {typists.length > 0 &&
              (typists.length === 1
                ? `${typists[0]} est en train d'écrire`
                : `${typists.length} personnes sont en train d'écrire`)}
          </p>
          {notice && (
            <p className="notice info" role="status">
              {notice}
            </p>
          )}
          {failure && (
            <p className="notice" role="alert" data-testid="thread-failure">
              {failure}
            </p>
          )}
          {detail &&
            (canWrite ? (
              composer(null)
            ) : (
              <p className="thread-closed" data-testid="thread-closed">
                {detail.why_not}. Vous pouvez relire la conversation.
              </p>
            ))}
        </>
      )}

      {reading && detail?.shared && (
        <SharedHistory
          group={line.id}
          shared={detail.shared}
          nameOf={nameOf}
          me={me}
          onClose={() => setReading(false)}
        />
      )}
      {adding && line.person_id && (
        <AddPeople
          overview={overview}
          conversation={line.id}
          other={line.person_id}
          otherName={nameOf(line.person_id)}
          onClose={() => setAdding(false)}
          onOpened={(group) => {
            setAdding(false)
            onOpen(group)
          }}
        />
      )}
      {acting && (
        <Dialog
          label="Actions sur le message"
          onClose={() => setActing(null)}
          testId="message-actions"
        >
          {step === 'menu' && acting.deleted && (
            <div className="form message-menu">
              <h2>Message supprimé</h2>
              <p className="discreet">Son contenu est encore transmis si vous le signalez.</p>
              <MenuButton
                icon="alert"
                label="Signaler ce message"
                testId="message-report"
                onClick={() => setStep('report')}
              />
            </div>
          )}
          {step === 'menu' && !acting.deleted && (
            <div className="form message-menu">
              <h2>{nameOf(acting.author_id)}</h2>
              {canWrite && (
                <div className="reaction-choice" role="group" aria-label="Réagir">
                  {REACTIONS.map(({ code, sign, label }) => {
                    const mine = acting.reactions.some(
                      (r) => r.reaction === code && r.people.includes(me),
                    )
                    return (
                      <button
                        key={code}
                        type="button"
                        aria-label={label}
                        title={label}
                        aria-pressed={mine}
                        onClick={() => {
                          setActing(null)
                          toggle(acting, code, !mine)
                        }}
                        data-testid={`react-${code}`}
                      >
                        {sign}
                      </button>
                    )
                  })}
                </div>
              )}
              {canWrite && (
                <MenuButton
                  icon="reply"
                  label="Répondre"
                  testId="message-reply"
                  onClick={() => {
                    answer(acting)
                    setActing(null)
                  }}
                />
              )}
              {acting.body && (
                <MenuButton
                  icon="copy"
                  label="Copier le texte"
                  testId="message-copy"
                  onClick={() => {
                    void navigator.clipboard.writeText(
                      decodeMentions(acting.body ?? '', nameOf)
                        .text.split('\n')
                        .map(withoutMarks)
                        .join('\n'),
                    )
                    setActing(null)
                  }}
                />
              )}
              {posts && !line.private && !acting.poll && (
                <MenuButton
                  icon="forward"
                  label="Transférer"
                  testId="message-forward"
                  onClick={() => {
                    setForwarding(acting)
                    setActing(null)
                  }}
                />
              )}
              <MenuButton
                icon="bookmark"
                label={acting.saved ? 'Ne plus garder' : 'Garder pour plus tard'}
                testId="message-save"
                onClick={() => {
                  setActing(null)
                  void run(() => saveMessage(acting.id, !acting.saved)).then(
                    (ok) => ok && replace({ ...acting, saved: !acting.saved }),
                  )
                }}
              />
              <MenuButton
                icon="clock"
                label="Me le rappeler"
                testId="message-remind"
                onClick={() => {
                  setReminding(acting)
                  setActing(null)
                }}
              />
              {detail?.can_pin && (
                <MenuButton
                  icon="pin"
                  label={acting.pinned ? 'Ne plus épingler' : 'Épingler pour tous'}
                  testId="message-pin"
                  onClick={() => {
                    setActing(null)
                    void run(() => pinMessage(acting.id, !acting.pinned)).then((ok) => {
                      if (!ok) return
                      replace({ ...acting, pinned: !acting.pinned })
                      void loadDetail()
                    })
                  }}
                />
              )}
              {acting.author_id === me ? (
                <>
                  {canWrite && !acting.forwarded_author && !acting.poll && (
                    <MenuButton
                      icon="signatures"
                      label="Modifier"
                      testId="message-edit"
                      onClick={() => {
                        setReply(null)
                        setAnswering(acting.thread_id)
                        setEditing(acting)
                        setActing(null)
                      }}
                    />
                  )}
                  <MenuButton
                    icon="close"
                    label="Supprimer"
                    testId="message-delete"
                    onClick={() => setStep('delete')}
                  />
                </>
              ) : (
                <MenuButton
                  icon="alert"
                  label="Signaler ce message"
                  testId="message-report"
                  onClick={() => setStep('report')}
                />
              )}
            </div>
          )}
          {step === 'delete' && (
            <div className="form">
              <h2>Supprimer ce message ?</h2>
              <p>
                Il disparaît tout de suite pour tout le monde. Son contenu est effacé pour de bon
                après 30 jours.
              </p>
              <div className="actions">
                <button type="button" className="button secondary" onClick={() => setActing(null)}>
                  Garder
                </button>
                <button
                  type="button"
                  className="button danger"
                  onClick={() => {
                    setActing(null)
                    void run(() => deleteMessage(acting.id)).then((ok) => {
                      if (!ok) return
                      replace({
                        ...acting,
                        body: null,
                        deleted: true,
                        pinned: false,
                        attachments: [],
                        reactions: [],
                        reply_to: null,
                        priority: 'normal',
                        card: null,
                        forwarded_author: null,
                        saved: false,
                        poll: null,
                      })
                      if (reply?.id === acting.id) setReply(null)
                      if (acting.thread_id) refreshShown(acting.thread_id)
                      onChanged()
                    })
                  }}
                  data-testid="message-delete-confirm"
                >
                  Supprimer
                </button>
              </div>
            </div>
          )}
          {step === 'report' && (
            <div className="report-form">
              <h2>Signaler ce message</h2>
              <p>
                Le message et quelques messages autour (5 avant, 5 après) sont transmis au
                Président, ou à un fondateur si le Président est concerné. Le reste de la
                conversation reste privé. Si un de ces messages a été corrigé, le texte d'avant est
                transmis aussi.
              </p>
              <ReasonForm
                label="Pourquoi ?"
                name="report-reason"
                submit="Signaler"
                testId="message-report-send"
                onBack={() => setStep('menu')}
                onSubmit={async (reason) => {
                  const ok = await run(async () => {
                    const { handled } = await reportMessage(acting.id, reason)
                    setNotice(
                      handled
                        ? 'Message signalé. La personne qui le traite est prévenue.'
                        : "Signalement enregistré, mais personne ne peut le traiter pour l'instant : le Président et les fondateurs sont concernés ou absents.",
                    )
                  })
                  setActing(null)
                  return ok
                }}
              />
            </div>
          )}
        </Dialog>
      )}

      {forwarding && (
        <SendTo
          title="Transférer"
          onSend={(conversation) => forwardMessage(forwarding.id, conversation)}
          onClose={() => setForwarding(null)}
        >
          <p className="discreet">
            Une copie part avec le nom de son auteur. Elle reste, même si l'original est supprimé.
          </p>
        </SendTo>
      )}

      {reminding && (
        <When
          title="Me le rappeler"
          help="Vous seul recevez ce rappel, à l'heure de votre appareil."
          submit="Me le rappeler"
          testId="remind"
          onClose={() => setReminding(null)}
          onChoose={async (at) => {
            await remindMessage(reminding.id, at)
            setReminding(null)
            setNotice(`Rappel prévu : ${formatDate(at.toISOString())}. Il est dans « À venir ».`)
          }}
        />
      )}

      {polling && (
        <NewPoll
          conversation={line.id}
          onClose={() => setPolling(false)}
          onCreated={(sent) => {
            setPolling(false)
            setDivider(null)
            if (more.newer) void show(null)
            else {
              place.current = { kind: 'bottom' }
              replace(sent)
            }
            onChanged()
          }}
        />
      )}

      {panel && detail && (
        <DetailsPanel
          line={line}
          detail={detail}
          overview={overview}
          people={people}
          online={online}
          nameOf={nameOf}
          onClose={() => setPanel(false)}
          onThread={onThread}
          onLeft={onBack}
          onChanged={() => {
            void loadDetail()
            onChanged()
          }}
        />
      )}
    </section>
  )
}

function without(map: ReadonlyMap<string, number>, key: string): ReadonlyMap<string, number> {
  const next = new Map(map)
  next.delete(key)
  return next
}

function MenuButton({
  icon,
  label,
  testId,
  onClick,
}: {
  icon: IconName
  label: string
  testId: string
  onClick: () => void
}) {
  return (
    <button type="button" className="menu-button" onClick={onClick} data-testid={testId}>
      <Icon name={icon} />
      {label}
    </button>
  )
}

/** « Vu », sous le dernier message, s'il est de moi. */
function Receipt({
  messages,
  detail,
  me,
  nameOf,
  direct,
}: {
  messages: Message[]
  detail: Detail | null
  me: string
  nameOf: (id: string) => string
  direct: boolean
}) {
  const last = messages.at(-1)
  if (!detail || !last || last.author_id !== me || last.deleted) return null
  const readers = detail.read_until.filter((r) => r.seq >= last.seq).map((r) => r.person_id)
  if (readers.length === 0) return null
  return (
    <p className="thread-seen" data-testid="seen">
      {direct ? 'Vu' : `Vu par ${readers.map(nameOf).join(', ')}`}
    </p>
  )
}
