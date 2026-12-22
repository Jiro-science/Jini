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
  type Tab,
} from './api'
import AddPeople from './AddPeople'
import Composer from './Composer'
import { formatDate, formatDayTitle, sameDay } from './dates'
import DetailsPanel from './DetailsPanel'
import DepartmentTab from './Tabs'
import When from './When'
import { useLive } from './live'
import MessageItem from './MessageItem'
import { statusOf } from './names'
import SendTo from './SendTo'
import SharedHistory from './SharedHistory'
import { Face } from './people'
import { REACTIONS } from './reactions'
import { decodeMentions, summary } from './mentions'
import { NewPoll } from './Poll'

const TYPING_SHOWN = 6000
const SAME_BURST = 5 * 60_000
const TABS: Record<Tab, string> = {
  budget: 'Budget',
  expenses: 'À valider',
  documents: 'Documents',
}

function merge(before: Message[], more: Message[]): Message[] {
  const all = new Map(before.map((m) => [m.id, m]))
  for (const m of more) all.set(m.id, m)
  return [...all.values()].sort((a, b) => a.seq - b.seq)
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

/** Une conversation ouverte, ou un fil d'un canal. Remontée à chaque changement (`key`). */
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
  /** Premier message du fil ouvert ; null : la conversation, sans ses fils. */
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
  const [messages, setMessages] = useState<Message[] | null>(null)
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
  // Onglet de Jini ouvert ; null : la discussion.
  const [tab, setTab] = useState<Tab | null>(null)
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
      fetchMessages(line.id, root ? { ...where, thread: root } : where, passive),
    [line.id, root],
  )

  const loadDetail = useCallback(
    (passive = false) =>
      fetchDetail(line.id, passive)
        .then(setDetail)
        .catch(() => undefined),
    [line.id],
  )

  const show = useCallback(
    (id: string | null) =>
      load(id ? { around: id } : {}).then(
        (page) => {
          place.current = id ? { kind: 'message', id } : { kind: 'bottom' }
          setHighlight(id)
          setMessages(page.messages)
          setMore({ older: page.has_older, newer: page.has_newer })
          if (!id) {
            const unread = root
              ? (page.messages.find((m) => m.id === root)?.thread?.unread ?? 0)
              : unreadAtOpening.current
            setDivider(firstUnread(page.messages, unread, me))
          }
          setFailure(null)
        },
        (error: unknown) =>
          setFailure(
            error instanceof ApiError && error.status === 404
              ? "Ce message n'est plus disponible."
              : why(error),
          ),
      ),
    [load, me, root],
  )

  useEffect(() => {
    void show(target)
  }, [show, target])
  useEffect(() => {
    void loadDetail()
  }, [loadDetail])

  // Lu : seulement si les derniers messages sont affichés et la page sous les yeux.
  const newest = messages?.at(-1)
  const readUpTo = more.newer ? undefined : newest?.seq
  const read = useRef(0)
  const sayRead = useCallback(() => {
    if (!readUpTo || tab || document.hidden || readUpTo <= read.current) return
    read.current = readUpTo
    void markRead(line.id, readUpTo, root).then(onChanged, () => undefined)
  }, [line.id, onChanged, readUpTo, root, tab])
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
  }, [messages, tab])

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
    if (found.length === 0) return
    if (nearBottom.current && (found.at(-1)?.seq ?? 0) > known) place.current = { kind: 'bottom' }
    setMessages((before) => merge(before ?? [], found))
  }, [load, messages, more.newer])

  function stopTyping(id: string) {
    setTyping((before) => (before.has(id) ? without(before, id) : before))
  }

  function refreshShown(id: string) {
    if (!messages?.some((m) => m.id === id)) return
    load({ around: id }, true)
      .then((page) =>
        // Seulement les messages déjà affichés : pas de trou dans la suite.
        setMessages((before) => {
          const shown = new Set(before?.map((m) => m.id))
          return merge(
            before ?? [],
            page.messages.filter((m) => shown.has(m.id)),
          )
        }),
      )
      .catch(() => undefined)
  }

  useLive(true, (event) => {
    if (event.kind === 'resync') {
      catchUp().catch(() => undefined)
      void loadDetail(true)
      return
    }
    if (event.conversation !== line.id) return
    if (event.kind === 'message' && (event.thread ?? null) !== root) {
      // Une réponse dans un fil : le canal n'en montre que le compte.
      if (!root && event.thread) {
        refreshShown(event.thread)
        void loadDetail(true)
      }
    } else if (event.kind === 'message') {
      catchUp().catch(() => undefined)
      if (event.by) stopTyping(event.by)
    } else if (event.kind === 'changed' && event.message) {
      refreshShown(event.message)
      void loadDetail(true)
    } else if (event.kind === 'read' || event.kind === 'conversation') void loadDetail(true)
    else if (event.kind === 'typing' && !root && event.by && event.by !== me) {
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

  function send(body: string, files: string[], priority: Priority): Promise<boolean> {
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
        thread_id: root,
      })
      setReply(null)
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
      const page = await load({ around: message.id }, true)
      const fresh = page.messages.find((m) => m.id === message.id)
      if (fresh) replace(fresh)
    })
  }

  function openTab(next: Tab | null) {
    if (!next && tab) place.current = { kind: 'bottom' }
    setTab(next)
  }

  function jump(id: string) {
    setPanel(false)
    if (tab) {
      setTab(null)
      void show(id)
      return
    }
    if (messages?.some((m) => m.id === id)) {
      setHighlight(id)
      document.getElementById(`message-${id}`)?.scrollIntoView({ block: 'center' })
    } else void show(id)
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
  const waiting = root ? [] : (detail?.threads.filter((m) => m.thread?.unread) ?? [])

  return (
    <section className="thread" aria-label={line.name} data-testid="thread">
      <header className="thread-head">
        <button
          type="button"
          className={root ? 'icon-button thread-back always' : 'icon-button thread-back'}
          aria-label={root ? 'Revenir au canal' : 'Revenir aux conversations'}
          onClick={() => (root ? onThread(null) : onBack())}
          data-testid="thread-back"
        >
          <Icon name="chevron" />
        </button>
        {line.kind === 'direct' && (
          <Face person={other} online={online.has(line.person_id ?? '')} />
        )}
        <button
          type="button"
          className="thread-title"
          onClick={() => setPanel(true)}
          data-testid="thread-title"
        >
          <strong>{root ? 'Fil de discussion' : line.name}</strong>
          <small>
            {root
              ? [team?.name, line.name].filter(Boolean).join(' · ')
              : line.kind === 'direct'
                ? (statusOf(other) ??
                  (online.has(line.person_id ?? '') ? 'En ligne' : 'Conversation privée'))
                : [team?.name, participants.length > 0 && `${participants.length} personnes`]
                    .filter(Boolean)
                    .join(' · ')}
          </small>
        </button>
        {tools}
        {!root && line.person_id && overview.can_create_group && (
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
        <button
          type="button"
          className="icon-button"
          aria-label="Détails de la conversation"
          onClick={() => setPanel(true)}
        >
          <Icon name="settings" />
        </button>
      </header>

      {!root && detail?.department_id && detail.tabs.length > 0 && (
        <nav className="thread-tabs" aria-label="Onglets du pôle">
          {[null, ...detail.tabs].map((name) => (
            <button
              key={name ?? 'talk'}
              type="button"
              aria-current={name === tab ? 'page' : undefined}
              onClick={() => openTab(name)}
              data-testid={`tab-${name ?? 'talk'}`}
            >
              {name ? TABS[name] : 'Discussion'}
            </button>
          ))}
        </nav>
      )}
      {tab && detail?.department_id && (
        <DepartmentTab key={tab} tab={tab} department={detail.department_id} />
      )}

      {!root && detail?.shared && (
        <p className="thread-shared" data-testid="shared-notice">
          {nameOf(detail.shared.by)} a partagé l'historique de sa conversation avec{' '}
          {nameOf(detail.shared.other)}.{' '}
          <button type="button" onClick={() => setReading(true)} data-testid="open-shared">
            Relire
          </button>
        </p>
      )}

      {!tab && waiting.length > 0 && (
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

      {!tab && (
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
              <p className="thread-empty">Écrivez le premier message de cette conversation.</p>
            )}
            {more.older && (
              <button type="button" className="thread-more" onClick={() => void page('before')}>
                Messages plus anciens
              </button>
            )}
            <ol>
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
                  <MessageItem
                    key={message.id}
                    message={message}
                    author={people.get(message.author_id)}
                    me={me}
                    first={first}
                    fresh={at.getTime() > openedAt}
                    nameOf={nameOf}
                    canAct={canWrite}
                    highlighted={highlight === message.id}
                    onReact={(reaction, active) => toggle(message, reaction, active)}
                    onReply={() => {
                      setEditing(null)
                      setReply(message)
                    }}
                    onMore={() => act(message)}
                    onJump={jump}
                    onThread={root ? undefined : () => onThread(message.id)}
                    onVote={(option) =>
                      void run(async () => replace(await votePoll(message.id, option)))
                    }
                    onClosePoll={() => void run(async () => replace(await closePoll(message.id)))}
                  />,
                ]
              })}
            </ol>
            {messages && !more.newer && !root && (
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
              <Composer
                key={editing?.id ?? 'new'}
                conversation={root ? `${line.id}:${root}` : line.id}
                placeholder={root ? 'Répondre dans le fil' : undefined}
                onPoll={root ? undefined : () => setPolling(true)}
                mentionable={participants
                  .filter((id) => id !== me)
                  .flatMap((id) => people.get(id) ?? [])}
                nameOf={nameOf}
                replyTo={reply}
                editing={editing}
                onCancel={() => {
                  setReply(null)
                  setEditing(null)
                }}
                onSend={send}
                onSchedule={(body, priority, at) =>
                  scheduleMessage(line.id, { body, priority, thread_id: root }, at)
                }
                onTyping={() => {
                  if (!root) void sayTyping(line.id).catch(() => undefined)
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
                    setEditing(null)
                    setReply(acting)
                    setActing(null)
                  }}
                />
              )}
              {canWrite && line.kind === 'channel' && !root && (
                <MenuButton
                  icon="thread"
                  label="Répondre dans un fil"
                  testId="message-thread"
                  onClick={() => onThread(acting.id)}
                />
              )}
              {acting.body && (
                <MenuButton
                  icon="copy"
                  label="Copier le texte"
                  testId="message-copy"
                  onClick={() => {
                    void navigator.clipboard.writeText(
                      decodeMentions(acting.body ?? '', nameOf).text,
                    )
                    setActing(null)
                  }}
                />
              )}
              {line.kind === 'channel' && !acting.poll && (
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
          onJump={(m) => (m.thread_id ? onThread(m.thread_id, m.id) : jump(m.id))}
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
