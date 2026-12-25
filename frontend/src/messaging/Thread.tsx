import { usePreferences } from './prefs'
import { useSteady } from './steady'
import { formatMoment } from '../format'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import Icon, { type IconName } from '../components/Icon'
import ReasonForm from '../components/ReasonForm'
import Waiting from '../components/Waiting'
import {
  closePoll,
  deleteMessage,
  editMessage,
  fetchDetail,
  fetchReaders,
  fetchReceipts,
  keepOpening,
  knownOpening,
  fetchMessages,
  forwardMessage,
  markRead,
  pinMessage,
  react,
  reportMessage,
  remindMessage,
  removeBanner,
  saveMessage,
  scheduleMessage,
  sayTyping,
  sendMessage,
  votePoll,
  type Attachment,
  type Contact,
  type Detail,
  type Line,
  type Message,
  type MessageReader,
  type Overview,
  type Priority,
  type Receipts,
  type ReactionCode,
} from './api'
import AddPeople from './AddPeople'
import Composer from './Composer'
import { formatDate, formatDayTitle, formatWhen, sameDay } from './dates'
import DetailsPanel from './DetailsPanel'
import Files from './Files'
import { Budget, DepartmentVault, ToValidate } from './Tabs'
import When from './When'
import { useLive, useReread } from './live'
import MessageItem, { type Tick } from './MessageItem'
import { statusOf } from './names'
import SendTo from './SendTo'
import SharedHistory from './SharedHistory'
import { PersonFace } from './people'
import { REACTIONS } from './reactions'
import { withoutMarks } from './markup'
import { decodeMentions, summary } from './mentions'
import { NewPoll } from './Poll'
import { BannerForm, BannerLine } from './Banner'
import FromVault from './FromVault'
import TypingDots from './TypingDots'

/** Messages gardés pour rouvrir la conversation sans attendre : une page du serveur. */
const PAGE = 50

type View = 'talk' | 'documents' | 'pinned' | 'budget' | 'expenses'
const VIEWS: Record<View, string> = {
  talk: 'Discussion',
  documents: 'Documents',
  pinned: 'Épinglés',
  budget: 'Budget',
  expenses: 'À valider',
}

function merge(before: Message[], more: Message[]): Message[] {
  const all = new Map(before.map((m) => [m.id, m]))
  for (const m of more) all.set(m.id, m)
  return [...all.values()].sort((a, b) => a.seq - b.seq)
}

/** Un message en train de partir, tel qu'il paraîtra. */
function draftOf(
  me: string,
  body: string,
  files: Attachment[],
  priority: Priority,
  cited: Message | null,
): Message {
  return {
    id: `sending-${crypto.randomUUID()}`,
    seq: Infinity,
    author_id: me,
    title: null,
    body: body.trim() || null,
    deleted: false,
    edited: false,
    pinned: false,
    banner: false,
    at: new Date().toISOString(),
    reply_to: cited && { id: cited.id, author_id: cited.author_id, excerpt: cited.body },
    // Une image pas encore rattachée ne se montre pas : son nom suffit.
    attachments: files.map((f) => ({ ...f, image: false })),
    reactions: [],
    priority,
    card: null,
    forwarded_author: null,
    saved: false,
    poll: null,
  }
}

function reacted(
  reactions: Message['reactions'],
  reaction: ReactionCode,
  me: string,
  active: boolean,
): Message['reactions'] {
  const others = reactions
    .map((r) => (r.reaction === reaction ? { ...r, people: r.people.filter((p) => p !== me) } : r))
    .filter((r) => r.people.length > 0)
  if (!active) return others
  return others.some((r) => r.reaction === reaction)
    ? others.map((r) => (r.reaction === reaction ? { ...r, people: [...r.people, me] } : r))
    : [...others, { reaction, people: [me] }]
}

function why(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return 'Trop de messages à la suite. Attendez une minute.'
    if (error.reason) return error.reason
  }
  return "Ce n'est pas passé. Vérifiez votre connexion, puis réessayez."
}

/** Les derniers messages sont à l'écran. */
const atEnd = (area: HTMLElement) => area.scrollHeight - area.scrollTop - area.clientHeight < 120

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

/** Une conversation ouverte : la même discussion simple à deux, en groupe et dans un canal
 * (ADR-0060). Remontée à chaque changement (`key`). */
export default function Thread({
  line,
  overview,
  people,
  nameOf,
  online,
  typing,
  target,
  vault,
  tools,
  onOpen,
  onBack,
  onChanged,
  onRead,
}: {
  line: Line
  overview: Overview
  people: ReadonlyMap<string, Contact>
  nameOf: (id: string) => string
  online: ReadonlySet<string>
  /** Qui écrit en ce moment (jamais dans un canal). */
  typing: string[]
  /** Message à montrer (recherche) ; sinon les derniers. */
  target: string | null
  /** Peut joindre un document du coffre-fort. */
  vault: boolean
  /** Choix de l'affichage. */
  tools: ReactNode
  /** Ouvre une conversation qui vient d'être créée. */
  onOpen: (conversation: string) => void
  onBack: () => void
  onChanged: () => void
  /** Lue : le nombre s'efface sans attendre le serveur. */
  onRead: (conversation: string) => void
}) {
  const me = overview.me
  const posts = line.kind === 'channel'
  const { opening, show_typing: showTyping } = usePreferences()
  // Déjà en mémoire (`keepOpening`) : elle s'ouvre sans attendre le serveur.
  const [known] = useState(() => (target ? {} : knownOpening(line.id)))
  const [messages, setMessages] = useState<Message[] | null>(known.page?.messages ?? null)
  // Partis, pas encore enregistrés : déjà visibles, à la fin.
  const [sending, setSending] = useState<Message[]>([])
  // Change quand il faut se placer sur un message déjà chargé.
  const [moved, setMoved] = useState(0)
  const [more, setMore] = useState({ older: known.page?.has_older ?? false, newer: false })
  const [detail, setDetail] = useState<Detail | null>(known.detail ?? null)
  const [failure, setFailure] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [divider, setDivider] = useState(() =>
    known.page ? firstUnread(known.page.messages, line.unread, me) : null,
  )
  const [highlight, setHighlight] = useState<string | null>(null)
  const [reply, setReply] = useState<Message | null>(null)
  const [editing, setEditing] = useState<Message | null>(null)
  const [acting, setActing] = useState<Message | null>(null)
  const [step, setStep] = useState<'menu' | 'delete' | 'report' | 'readers'>('menu')
  const [forwarding, setForwarding] = useState<Message | null>(null)
  const [panel, setPanel] = useState(false)
  const [adding, setAdding] = useState(false)
  const [reading, setReading] = useState(false)
  const [joining, setJoining] = useState<'poll' | 'banner' | 'vault' | null>(null)
  const [reminding, setReminding] = useState<Message | null>(null)
  const [view, setView] = useState<View>('talk')
  const scroller = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLOListElement>(null)
  // Où se placer après l'affichage : en bas, sur un message, ou garder la place.
  const place = useRef<
    { kind: 'bottom' } | { kind: 'message'; id: string } | { kind: 'keep'; height: number } | null
  >(
    known.page
      ? divider && opening === 'last_read'
        ? { kind: 'message', id: divider }
        : { kind: 'bottom' }
      : null,
  )
  const nearBottom = useRef(true)
  const unreadAtOpening = useRef(line.unread)
  const shownFirst = useRef(known.page?.messages ?? null)
  const loading = useRef(false)
  // Envois en cours : leur nombre, leur ordre.
  const leaving = useRef(0)
  const queue = useRef<Promise<unknown>>(Promise.resolve())
  // La bulle qui montrait déjà un message pendant son envoi reste la même une fois enregistré.
  const [drawnAs, setDrawnAs] = useState<ReadonlyMap<string, string>>(new Map())
  // Arrivé pendant qu'on lit : il glisse en place. Le reste s'affiche sans mouvement.
  const [openedAt] = useState(Date.now)

  const load = useCallback(
    (where: { before?: number; after?: number; around?: string }, passive = false) =>
      fetchMessages(line.id, where, passive),
    [line.id],
  )

  const loadDetail = useCallback(
    (passive = false) =>
      fetchDetail(line.id, passive)
        .then((found) => {
          setDetail(found)
          keepOpening(line.id, { detail: found })
        })
        .catch(() => undefined),
    [line.id],
  )

  /** Les derniers messages, ou autour d'un message. */
  const show = useCallback(
    (id: string | null) =>
      load(id ? { around: id } : {}).then(
        (page) => {
          const since = id ? null : firstUnread(page.messages, unreadAtOpening.current, me)
          const goal = id ?? (opening === 'last_read' ? since : null)
          // Ouverte depuis la mémoire : on n'y bouge plus, sauf pour montrer ce qui est nouveau.
          const already = shownFirst.current && !id
          if (!already || (goal && !shownFirst.current?.some((m) => m.id === goal)))
            place.current = goal ? { kind: 'message', id: goal } : { kind: 'bottom' }
          else if (nearBottom.current && !goal) place.current = { kind: 'bottom' }
          shownFirst.current = null
          setHighlight(id)
          // Envoyé pendant cette relecture, partie avant lui : il reste.
          const last = page.messages.at(-1)?.seq ?? 0
          setMessages((before) =>
            page.has_newer
              ? page.messages
              : merge(
                  before?.filter((m) => m.author_id === me && m.seq > last) ?? [],
                  page.messages,
                ),
          )
          setMore({ older: page.has_older, newer: page.has_newer })
          if (!id) setDivider(since)
          setFailure(null)
        },
        (error: unknown) => {
          const gone = error instanceof ApiError && error.status === 404
          // Plus accessible : ce qui restait en mémoire disparaît de l'écran.
          if (gone) setMessages(null)
          setFailure(gone ? "Ce message n'est plus disponible." : why(error))
        },
      ),
    [load, me, opening],
  )

  useEffect(() => {
    void show(target)
  }, [show, target])
  useEffect(() => {
    void loadDetail()
  }, [loadDetail])

  // Lu : seulement si les derniers messages sont à l'écran et la page sous les yeux.
  const newest = messages?.at(-1)
  const readUpTo = more.newer ? undefined : newest?.seq
  const read = useRef(0)
  const sayRead = useCallback(() => {
    const area = scroller.current
    if (!readUpTo || view !== 'talk' || document.hidden || readUpTo <= read.current) return
    if (area && !atEnd(area)) return
    read.current = readUpTo
    onRead(line.id)
    void markRead(line.id, readUpTo).then(onChanged, () => {
      // Pas enregistré : le nombre revient, et la lecture se redira.
      read.current = 0
      onChanged()
    })
  }, [line.id, onChanged, onRead, readUpTo, view])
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
  }, [messages, moved, view])

  // La zone d'écriture grandit : les derniers messages restent visibles.
  useEffect(() => {
    const area = scroller.current
    if (!area) return
    const watch = new ResizeObserver(() => {
      if (nearBottom.current) area.scrollTop = area.scrollHeight
    })
    watch.observe(area)
    // Un sondage ou une image, chargés après, allongent aussi la discussion.
    if (list.current) watch.observe(list.current)
    return () => watch.disconnect()
  }, [view])

  // Pour la prochaine ouverture : la fin de la discussion, telle qu'on la quitte.
  useEffect(() => {
    if (!messages || more.newer) return
    const last = messages.slice(-PAGE)
    keepOpening(line.id, {
      page: {
        messages: last,
        has_older: more.older || last.length < messages.length,
        has_newer: false,
      },
    })
  }, [line.id, messages, more])

  const catchUp = useCallback(async () => {
    if (!messages || more.newer) return
    // Un peu avant la fin : deux envois simultanés peuvent s'enregistrer dans le désordre.
    let after = messages.at(-10)?.seq ?? 0
    const known = messages.at(-1)?.seq ?? 0
    let found: Message[] = []
    for (let newer = true; newer;) {
      const page = await load({ after }, true)
      found = merge(found, page.messages)
      after = page.messages.at(-1)?.seq ?? after
      newer = page.has_newer
    }
    // Le mien, encore en train de partir : il prendra sa place avec la réponse à son envoi.
    if (leaving.current > 0) found = found.filter((m) => m.author_id !== me || m.seq <= known)
    if (found.length === 0) return
    if (found.some((m) => m.banner && m.seq > known)) void loadDetail(true)
    if (nearBottom.current && (found.at(-1)?.seq ?? 0) > known) place.current = { kind: 'bottom' }
    setMessages((before) => merge(before ?? [], found))
  }, [load, loadDetail, me, messages, more.newer])

  async function reread(id: string): Promise<void> {
    if (!messages?.some((m) => m.id === id)) return
    const page = await load({ around: id }, true)
    // Seulement les messages déjà affichés : pas de trou dans la suite.
    setMessages((before) => {
      const shown = new Set(before?.map((m) => m.id))
      return merge(
        before ?? [],
        page.messages.filter((m) => shown.has(m.id)),
      )
    })
  }

  // Les coches de mes messages. Seulement s'il en reste une à changer : dans un grand canal, les
  // nouveautés des autres ne font rien relire.
  const [ticks, setTicks] = useState<Receipts>({ arrived: 0, read: 0 })
  const keepTicks = useReread(() => fetchReceipts(line.id).then(setTicks))
  const mine = messages?.findLast((m) => m.author_id === me && !m.deleted)?.seq ?? 0
  const pending = mine > ticks.read
  useEffect(() => {
    if (mine) keepTicks()
  }, [keepTicks, mine])

  const keepUp = useReread(catchUp)
  const keepDetail = useReread(() => fetchDetail(line.id, true).then(setDetail))

  useLive(true, (event) => {
    if (event.kind === 'resync') {
      keepUp()
      keepDetail()
      if (pending) keepTicks()
      return
    }
    // Quelqu'un arrive : mes messages lui parviennent.
    if (event.kind === 'presence' && mine > ticks.arrived) keepTicks()
    if (event.conversation !== line.id) return
    if (event.kind === 'message') keepUp()
    else if (event.kind === 'changed' && event.message) {
      reread(event.message).catch(() => undefined)
      keepDetail()
    } else if (event.kind === 'read') keepTicks()
    else if (event.kind === 'conversation') keepDetail()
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
    setMessages((before) => merge(before ?? [], [message]))
  }

  /** Mon message vient de partir : on le voit, en bas. */
  async function follow(sent: Message) {
    setDivider(null)
    if (more.newer) await show(null)
    else {
      place.current = { kind: 'bottom' }
      replace(sent)
    }
    onChanged()
  }

  async function send(body: string, files: Attachment[], priority: Priority): Promise<boolean> {
    if (editing)
      return run(async () => {
        replace(await editMessage(editing.id, body))
        setEditing(null)
        if (editing.banner) void loadDetail(true)
      })
    // Visible tout de suite, avec une petite horloge ; confirmé ou rendu à la réponse du serveur.
    const cited = reply
    const draft = draftOf(me, body, files, priority, cited)
    leaving.current += 1
    setReply(null)
    setDivider(null)
    if (!more.newer) place.current = { kind: 'bottom' }
    setSending((before) => [...before, draft])
    // L'un après l'autre : ils arrivent dans l'ordre où ils sont écrits.
    const mine = queue.current.then(() =>
      sendMessage(line.id, {
        body,
        reply_to: cited?.id ?? null,
        attachments: files.map((f) => f.id),
        priority,
      }),
    )
    queue.current = mine.catch(() => undefined)
    const gone = () => {
      leaving.current -= 1
      setSending((before) => before.filter((m) => m.id !== draft.id))
    }
    try {
      const sent = await mine
      setDrawnAs((before) => new Map(before).set(sent.id, draft.id))
      gone()
      setFailure(null)
      await follow(sent)
      return true
    } catch (error) {
      gone()
      if (cited) setReply((since) => since ?? cited)
      setFailure(why(error))
      return false
    }
  }

  function toggle(message: Message, reaction: ReactionCode, active: boolean) {
    replace({ ...message, reactions: reacted(message.reactions, reaction, me, active) })
    void run(() => react(message.id, reaction, active)).then((ok) => {
      if (!ok) replace(message)
      reread(message.id).catch(() => undefined)
    })
  }

  function openView(next: View) {
    if (next === 'talk' && view !== 'talk') place.current = { kind: 'bottom' }
    setView(next)
  }

  /** Montre un message de la discussion. */
  function jump(id: string) {
    setPanel(false)
    nearBottom.current = false
    if (view !== 'talk' || !messages?.some((m) => m.id === id)) {
      setView('talk')
      void show(id)
      return
    }
    setHighlight(id)
    place.current = { kind: 'message', id }
    setMoved((n) => n + 1)
  }

  function answer(message: Message) {
    setEditing(null)
    setReply(message)
  }

  function act(message: Message) {
    setStep('menu')
    setActing(message)
  }

  const other = line.person_id ? people.get(line.person_id) : undefined
  const team = overview.teams.find((t) => t.id === line.team_id)
  const participants = detail?.participants ?? []
  const canWrite = detail?.can_write ?? false
  const views: View[] = [
    'talk',
    'documents',
    'pinned',
    ...(detail?.department_id
      ? (['budget', 'expenses'] as const).filter((v) => detail.tabs.includes(v))
      : []),
  ]

  const tickOf = (message: Message): Tick =>
    message.seq === Infinity
      ? 'sending'
      : message.seq <= ticks.read
        ? 'read'
        : message.seq <= ticks.arrived
          ? 'arrived'
          : 'sent'

  const onReact = useSteady(toggle)
  const onReply = useSteady(answer)
  const onMore = useSteady(act)
  const onJump = useSteady(jump)
  const onVote = useSteady((message: Message, option: string | null) =>
    run(async () => replace(await votePoll(message.id, option))),
  )
  const onClosePoll = useSteady(
    (message: Message) => void run(async () => replace(await closePoll(message.id))),
  )

  /** Les messages, chaque jour sous son titre. */
  const timeline = () =>
    [...(messages ?? []), ...(more.newer ? [] : sending)].map((message, i, all): ReactNode => {
      const previous = all[i - 1]
      const newDay = !previous || !sameDay(new Date(previous.at), new Date(message.at))
      const first =
        newDay ||
        message.id === divider ||
        previous.author_id !== message.author_id ||
        message.banner ||
        previous.banner
      return [
        newDay && (
          <li key={`day-${message.seq}`} className="thread-day">
            <span>{formatDayTitle(message.at)}</span>
          </li>
        ),
        message.id === divider && (
          <li key="new" className="thread-new" data-testid="new-messages">
            Nouveaux messages
          </li>
        ),
        <MessageItem
          key={drawnAs.get(message.id) ?? message.id}
          message={message}
          author={people.get(message.author_id)}
          people={people}
          me={me}
          first={first}
          named={line.kind !== 'direct'}
          tick={message.author_id === me ? tickOf(message) : null}
          fresh={new Date(message.at).getTime() > openedAt}
          nameOf={nameOf}
          canAct={canWrite}
          highlighted={highlight === message.id}
          onReact={onReact}
          onReply={onReply}
          onMore={onMore}
          onJump={onJump}
          onVote={onVote}
          onClosePoll={onClosePoll}
        />,
      ]
    })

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
          title="Détails de la conversation"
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
          className="icon-button thread-details"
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
                onOpen={(file) => jump(file.message_id)}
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
                    <button type="button" onClick={() => jump(m.id)} data-testid="pinned-message">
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
      {view === 'talk' && detail?.shared && (
        <p className="thread-shared" data-testid="shared-notice">
          {nameOf(detail.shared.by)} a partagé l'historique de sa conversation avec{' '}
          {nameOf(detail.shared.other)}.{' '}
          <button type="button" onClick={() => setReading(true)} data-testid="open-shared">
            Relire
          </button>
        </p>
      )}

      {view === 'talk' && detail?.banner && (
        <BannerLine
          banner={detail.banner}
          nameOf={nameOf}
          me={me}
          onJump={() => detail.banner && jump(detail.banner.id)}
          onRemove={
            detail.can_remove_banner
              ? () =>
                  run(async () => {
                    if (detail.banner) await removeBanner(detail.banner.id)
                    await loadDetail(true)
                  })
              : undefined
          }
        />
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
              nearBottom.current = atEnd(area)
              sayRead()
              if (area.scrollTop < 80 && more.older) void page('before')
            }}
          >
            {!messages && !failure && (
              <div className="thread-waiting">
                <Waiting />
              </div>
            )}
            {messages?.length === 0 && sending.length === 0 && (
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
            <ol ref={list}>{timeline()}</ol>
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
            {typing.length > 0 && <TypingDots />}
            {typing.length > 0 &&
              (typing.length === 1
                ? `${nameOf(typing[0] ?? '')} écrit…`
                : `${typing.length} personnes écrivent…`)}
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
              <Composer
                key={editing?.id ?? 'new'}
                conversation={line.id}
                placeholder={
                  posts
                    ? `Écrire dans ${line.name}`
                    : other
                      ? `Écrire à ${other.given_name}`
                      : undefined
                }
                mentionable={participants
                  .filter((id) => id !== me)
                  .flatMap((id) => people.get(id) ?? [])}
                calls={detail.calls}
                nameOf={nameOf}
                replyTo={reply}
                editing={editing}
                onCancel={() => {
                  setReply(null)
                  setEditing(null)
                }}
                onSend={send}
                onSchedule={(body, priority, at) =>
                  scheduleMessage(line.id, { body, priority }, at)
                }
                joins={[
                  ...(vault ? (['vault'] as const) : []),
                  'poll',
                  ...(detail.can_banner ? (['banner'] as const) : []),
                ]}
                onJoin={setJoining}
                onTyping={() => {
                  if (showTyping) void sayTyping(line.id).catch(() => undefined)
                }}
              />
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
                  replace({ ...acting, saved: !acting.saved })
                  void run(() => saveMessage(acting.id, !acting.saved)).then(
                    (ok) => ok || replace(acting),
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
              {detail?.can_pin && !(acting.banner && detail.banner?.id === acting.id) && (
                <MenuButton
                  icon="pin"
                  label={acting.pinned ? 'Ne plus épingler' : 'Épingler pour tous'}
                  testId="message-pin"
                  onClick={() => {
                    setActing(null)
                    replace({ ...acting, pinned: !acting.pinned })
                    void run(() => pinMessage(acting.id, !acting.pinned)).then((ok) => {
                      if (!ok) replace(acting)
                      void loadDetail()
                    })
                  }}
                />
              )}
              {acting.author_id === me ? (
                <>
                  {!acting.banner && (
                    <MenuButton
                      icon="seen"
                      label="Vu par"
                      testId="message-readers"
                      onClick={() => setStep('readers')}
                    />
                  )}
                  {canWrite && !acting.forwarded_author && !acting.poll && (
                    <MenuButton
                      icon="signatures"
                      label="Modifier"
                      testId="message-edit"
                      onClick={() => {
                        setReply(null)
                        setEditing(acting)
                        setActing(null)
                      }}
                    />
                  )}
                  {detail?.can_delete && (
                    <MenuButton
                      icon="close"
                      label="Supprimer"
                      testId="message-delete"
                      onClick={() => setStep('delete')}
                    />
                  )}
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
          {step === 'readers' && (
            <Readers message={acting} nameOf={nameOf} onBack={() => setStep('menu')} />
          )}
          {step === 'delete' && (
            <div className="form">
              <h2>Supprimer ce message ?</h2>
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
                        title: null,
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
                      if (acting.banner) void loadDetail(true)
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
                        : "Signalement enregistré, mais personne ne peut le traiter pour l'instant : le Président et les fondateurs sont concernés ou absents.",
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
            setNotice(`Rappel prévu : ${formatDate(at.toISOString())}. Il est dans « À venir ».`)
          }}
        />
      )}

      {joining === 'poll' && (
        <NewPoll
          conversation={line.id}
          onClose={() => setJoining(null)}
          onCreated={(sent) => {
            setJoining(null)
            void follow(sent)
          }}
        />
      )}
      {joining === 'banner' && (
        <BannerForm
          conversation={line.id}
          replaces={detail?.banner !== null}
          onClose={() => setJoining(null)}
          onPublished={(sent) => {
            setJoining(null)
            void loadDetail(true)
            void follow(sent)
          }}
        />
      )}
      {joining === 'vault' && (
        <FromVault
          conversation={line.id}
          onClose={() => setJoining(null)}
          onSent={(sent) => {
            setJoining(null)
            void follow(sent)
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

/** « Vu par », dans le menu de mon message : qui, et quand. */
function Readers({
  message,
  nameOf,
  onBack,
}: {
  message: Message
  nameOf: (id: string) => string
  onBack: () => void
}) {
  const [readers, setReaders] = useState<MessageReader[] | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    fetchReaders(message.id).then(setReaders, () => setFailed(true))
  }, [message.id])
  return (
    <div className="form" data-testid="readers">
      <h2>Vu par</h2>
      {failed ? (
        <p role="alert">Ce n'est pas passé. Réessayez dans un instant.</p>
      ) : !readers ? (
        <p className="discreet">Lecture…</p>
      ) : readers.length === 0 ? (
        <p className="discreet">Personne pour l'instant.</p>
      ) : (
        <ul className="readers">
          {readers.map((r) => (
            <li key={r.person_id} data-testid="reader">
              <span>{nameOf(r.person_id)}</span>
              {r.read_at && <time dateTime={r.read_at}>{formatMoment(r.read_at)}</time>}
            </li>
          ))}
        </ul>
      )}
      <p className="discreet">Qui ne montre pas ses lectures n'apparaît pas ici.</p>
      <div className="actions">
        <button type="button" className="button secondary" onClick={onBack}>
          Retour
        </button>
      </div>
    </div>
  )
}
