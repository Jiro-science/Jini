import { ApiError, fetchCsrfToken, isObject, NotSignedInError } from '../api'

// Appels de la messagerie (SPEC §6.L). Une relecture déclenchée par la page elle-même porte
// `X-Jini-Passive` : elle ne prolonge pas la session.

const BASE = '/api/messaging'

export type PersonStatus = { text: string; until: string }
export type CardKind = 'expense' | 'document' | 'objective'
export type CardContent = {
  kind: CardKind
  id: string
  title: string
  detail: string
  amount_xaf: string | null
}
export type Card = { content: CardContent | null }
export type Priority = 'normal' | 'important' | 'urgent'
export type Contact = {
  id: string
  given_name: string
  family_name: string
  photo: string | null
  contact: boolean
  member: boolean
  status: PersonStatus | null
}
export type Line = {
  id: string
  kind: 'direct' | 'group' | 'channel'
  name: string
  /** Faux : groupe sans nom, montré avec les prénoms de ses participants. */
  named: boolean
  team_id: string | null
  general: boolean
  person_id: string | null
  last: {
    author_id: string
    excerpt: string | null
    has_files: boolean
    has_card: boolean
    at: string
  } | null
  unread: number
  mentions: number
  /** Fils suivis qui ont une nouveauté. */
  threads_unread: number
  marked_unread: boolean
  muted: boolean
  pinned: boolean
}
export type Team = {
  id: string
  kind: 'company' | 'department' | 'shared'
  name: string
  can_add_channel: boolean
  can_manage: boolean
  members: string[]
}
/** Groupe quitté depuis 30 jours au plus : lisible jusqu'au départ, rien d'autre. */
export type FormerGroup = { id: string; name: string; left_at: string; until: string }
export type FormerMessage = {
  id: string
  seq: number
  author_id: string
  forwarded_author: string | null
  body: string | null
  deleted: boolean
  at: string
  attachments: { id: string; name: string }[]
  card: Card | null
  options: string[]
}
export type Overview = {
  me: string
  can_create_group: boolean
  can_create_team: boolean
  read_receipts: boolean
  push_key: string | null
  people: Contact[]
  teams: Team[]
  conversations: Line[]
  former: FormerGroup[]
  reports_to_handle: number
  /** Rappels arrivés, et envois prévus qui attendent une décision. */
  later: number
}
export type Attachment = {
  id: string
  name: string
  kind: string
  size_bytes: number
  image: boolean
}
export type ReactionCode =
  'like' | 'heart' | 'laugh' | 'surprise' | 'sad' | 'thanks' | 'done' | 'seen'
export type Poll = {
  options: { id: string; label: string; people: string[] }[]
  closed_at: string | null
}
export type Message = {
  id: string
  seq: number
  author_id: string
  body: string | null
  deleted: boolean
  edited: boolean
  pinned: boolean
  at: string
  reply_to: { id: string; author_id: string; excerpt: string | null } | null
  attachments: Attachment[]
  reactions: { reaction: ReactionCode; people: string[] }[]
  priority: Priority
  card: Card | null
  /** Auteur d'origine d'un message transféré. */
  forwarded_author: string | null
  saved: boolean
  poll: Poll | null
  /** Fil dont ce message est une réponse. */
  thread_id: string | null
  /** Fil ouvert sous ce message. */
  thread: { replies: number; unread: number; last_at: string } | null
}
export type MessagePage = { messages: Message[]; has_older: boolean; has_newer: boolean }
export type Tab = 'budget' | 'expenses' | 'documents'
export type Detail = {
  id: string
  participants: string[]
  can_write: boolean
  why_not: string | null
  can_change: boolean
  can_pin: boolean
  pinned: Message[]
  threads: Message[]
  /** Canal d'un pôle : le pôle, et les onglets ouverts à la personne. */
  department_id: string | null
  tabs: Tab[]
  read_until: { person_id: string; seq: number }[]
  /** Historique d'une conversation à deux, ouvert à ce groupe. */
  shared: { by: string; other: string; at: string } | null
}
export type Hit = {
  conversation_id: string
  message_id: string
  thread_id: string | null
  author_id: string
  excerpt: string
  at: string
}
export type ReportLine = { id: string; reported_at: string; closed_at: string | null }
export type Report = ReportLine & {
  reporter_id: string
  reason: string | null
  outcome: string | null
  messages: {
    author_id: string
    body: string | null
    /** Textes d'avant une correction, dans les 30 jours d'avant le signalement. */
    replaced: { body: string | null; replaced_at: string }[]
    at: string
    reported: boolean
    attachments: { id: string; name: string }[]
    card: Card | null
    options: string[]
  }[]
}

async function answer(response: Response): Promise<unknown> {
  if (response.status === 401) throw new NotSignedInError()
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = isObject(body) ? body.detail : null
    throw new ApiError(
      response.status,
      isObject(detail) && typeof detail.code === 'string' ? detail.code : null,
      isObject(detail) && typeof detail.message === 'string' ? detail.message : null,
    )
  }
  if (!isObject(body)) throw new Error('Réponse inattendue')
  return body
}

// La réponse vient de notre API, dans les formes déclarées par ses modèles.
async function get<T>(path: string, passive = false, signal?: AbortSignal): Promise<T> {
  const headers: Record<string, string> = passive ? { 'X-Jini-Passive': '1' } : {}
  return (await answer(
    await fetch(`${BASE}${path}`, { signal, credentials: 'same-origin', headers }),
  )) as T
}

// Le jeton CSRF ne change pas pendant la session : une seule lecture, pour écrire sans attendre.
let csrf: Promise<string> | null = null

async function post<T>(
  path: string,
  body: BodyInit | null,
  headers: Record<string, string>,
): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    csrf ??= fetchCsrfToken()
    let token: string
    try {
      token = await csrf
    } catch (error) {
      csrf = null
      throw error
    }
    const response = await fetch(`${BASE}${path}`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { ...headers, 'X-CSRF-Token': token },
      body,
    })
    // Autre session ouverte entre-temps (nouvelle connexion) : le jeton se relit une fois.
    if (response.status === 403 && attempt === 0) {
      const fresh = await fetchCsrfToken()
      csrf = Promise.resolve(fresh)
      if (fresh !== token) continue
    }
    return (await answer(response)) as T
  }
}

function send<T = unknown>(path: string, body: unknown = {}, passive = false): Promise<T> {
  return post<T>(path, JSON.stringify(body), {
    'Content-Type': 'application/json',
    ...(passive ? { 'X-Jini-Passive': '1' } : {}),
  })
}

type Ref = { id: string }

export const fetchOverview = (passive = false, signal?: AbortSignal) =>
  get<Overview>('', passive, signal)
export const fetchUnread = () => get<{ conversations: number }>('/unread', true)
export const fetchPresence = () => get<{ online: string[] }>('/presence', true)
export const fetchDetail = (id: string, passive = false) =>
  get<Detail>(`/conversations/${id}`, passive)
export const fetchMessages = (
  id: string,
  where: { before?: number; after?: number; around?: string; thread?: string } = {},
  passive = false,
) => {
  const query = new URLSearchParams(
    Object.entries(where).map(([key, value]) => [key, String(value)]),
  )
  return get<MessagePage>(`/conversations/${id}/messages?${query.toString()}`, passive)
}

export const openDirect = (person: string) => send<Ref>('/direct', { person_id: person })
export const createGroup = (name: string, people: string[]) =>
  send<Ref>('/groups', { name: name.trim() || null, people })
export const extendConversation = (id: string, people: string[], share_history: boolean) =>
  send<Ref>(`/conversations/${id}/extend`, { people, share_history })
export const createTeam = (name: string, people: string[]) => send<Ref>('/teams', { name, people })
export const createChannel = (team: string, name: string) =>
  send<Ref>(`/teams/${team}/channels`, { name })
export const addMember = (team: string, person: string) =>
  send(`/teams/${team}/members`, { person_id: person })
export const removeMember = (team: string, person: string) =>
  send(`/teams/${team}/members/remove`, { person_id: person })
export const renameGroup = (id: string, name: string) => send(`/conversations/${id}/name`, { name })
export const addParticipant = (id: string, person: string, shareHistory: boolean) =>
  send(`/conversations/${id}/participants`, { person_id: person, share_history: shareHistory })
export const removeParticipant = (id: string, person: string) =>
  send(`/conversations/${id}/participants/remove`, { person_id: person })
export const changeState = (
  id: string,
  state: { muted?: boolean; pinned?: boolean; unread?: boolean },
) => send(`/conversations/${id}/state`, state)
// Lu parce que la conversation est affichée : pas une action qui prolonge la session.
export const markRead = (id: string, seq: number, thread: string | null) =>
  send(`/conversations/${id}/read`, { seq, thread_id: thread }, true)
export const sayTyping = (id: string) => send(`/conversations/${id}/typing`)
export const sendMessage = (
  id: string,
  message: {
    body: string
    reply_to?: string | null
    attachments?: string[]
    priority?: Priority
    card?: { kind: CardKind; id: string }
    thread_id?: string | null
  },
) => send<Message>(`/conversations/${id}/messages`, message)
export const createPoll = (id: string, question: string, options: string[]) =>
  send<Message>(`/conversations/${id}/polls`, { question, options })
export const votePoll = (id: string, option: string) =>
  send<Message>(`/messages/${id}/vote`, { option_id: option })
export const closePoll = (id: string) => send<Message>(`/messages/${id}/close-poll`)
export const forwardMessage = (id: string, conversation: string) =>
  send<Message>(`/messages/${id}/forward`, { conversation_id: conversation })
export const saveMessage = (id: string, saved: boolean) => send(`/messages/${id}/save`, { saved })
export const fetchSaved = () => get<{ messages: Hit[] }>('/saved')

export type Scheduled = {
  id: string
  conversation_id: string
  thread_id: string | null
  body: string
  priority: Priority
  send_at: string
  state: 'waiting' | 'late' | 'refused'
}
export type Later = {
  scheduled: Scheduled[]
  reminders: { remind_at: string; due: boolean; message: Hit }[]
}
export const fetchLater = () => get<Later>('/later')
export const scheduleMessage = (
  conversation: string,
  planned: { body: string; priority: Priority; thread_id: string | null },
  at: Date,
) =>
  send<Scheduled>(`/conversations/${conversation}/scheduled`, {
    ...planned,
    send_at: at.toISOString(),
  })
export const reschedule = (id: string, body: string, at: Date) =>
  send<Scheduled>(`/scheduled/${id}/edit`, { body, send_at: at.toISOString() })
export const cancelScheduled = (id: string) => send(`/scheduled/${id}/cancel`)
/** `null` : plus de rappel. */
export const remindMessage = (id: string, at: Date | null) =>
  send(`/messages/${id}/remind`, { remind_at: at?.toISOString() ?? null })
export const setStatus = (text: string, until: string) => send('/status', { text, until })
export const clearStatus = () => send('/status/clear')
export const editMessage = (id: string, body: string) =>
  send<Message>(`/messages/${id}/edit`, { body })
export const deleteMessage = (id: string) => send(`/messages/${id}/delete`)
export const react = (id: string, reaction: ReactionCode, active: boolean) =>
  send(`/messages/${id}/reaction`, { reaction, active })
export const pinMessage = (id: string, pinned: boolean) => send(`/messages/${id}/pin`, { pinned })
export const reportMessage = (id: string, reason: string) =>
  send<{ handled: boolean }>(`/messages/${id}/report`, { reason })
export const searchMessages = (query: string) =>
  send<{ hits: Hit[]; complete: boolean }>('/search', { query })
export const setReceipts = (on: boolean) => send('/preferences', { read_receipts: on })
type PastPage = { messages: FormerMessage[]; has_older: boolean }
const earlier = (before?: number) => (before === undefined ? '' : `?before=${before}`)
export const fetchFormer = (id: string, before?: number) =>
  get<PastPage>(`/former/${id}${earlier(before)}`)
export const fetchShared = (group: string, before?: number) =>
  get<PastPage>(`/conversations/${group}/shared${earlier(before)}`)
export const fetchReports = () => get<{ reports: ReportLine[] }>('/reports')
export const fetchReport = (id: string) => get<Report>(`/reports/${id}`)
export const closeReport = (id: string, reason: string) => send(`/reports/${id}/close`, { reason })
export const addDevice = (device: {
  endpoint: string
  public_key: string
  auth_secret: string
  resume: boolean
}) => send<{ active: boolean }>('/devices', device)
export const removeDevice = (endpoint: string) => send('/devices/remove', { endpoint })
/** Tous les appareils de la personne. */
export const silenceDevices = () => send('/devices/silence')

export const attachmentUrl = (id: string) => `${BASE}/attachments/${id}`
export const uploadAttachment = (file: File) =>
  post<Attachment>('/attachments', file, {
    'Content-Type': 'application/octet-stream',
    'X-File-Name': encodeURIComponent(file.name),
  })
