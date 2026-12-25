import { ApiError, fetchCsrfToken, isObject, NotSignedInError } from '../api'
import { call } from '../busy'
import { thenRecount } from './unread'
import { keep, memoryAge, peek } from '../memory'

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
  functions: string[]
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
  marked_unread: boolean
  pinned: boolean
  private: boolean
  /** Le canal ou son équipe : lecture seule. */
  closed: boolean
  /** Canal masqué pour soi. */
  hidden: boolean
  notify: Notify
}
export type Notify = 'all' | 'mentions' | 'none'
export type TeamColor = 'green' | 'amber' | 'blue' | 'purple' | 'orange' | 'teal' | 'navy'
/** Mention de tous : dans un groupe, dans un canal, dans l'équipe du canal. */
export type Call = 'all' | 'channel' | 'team'
export type RuleKind = 'everyone' | 'employees' | 'shareholders' | 'departments'
/** Règle d'une équipe automatique ; les pôles seulement pour « departments ». */
export type Rule = { kind: RuleKind; departments: string[] }
export type Exclusion = { person_id: string; excluded_by: string; excluded_at: string }
export type Team = {
  id: string
  kind: 'company' | 'department' | 'shared'
  name: string
  color: TeamColor
  /** Change avec l'image ; vide : l'initiale. */
  logo: string | null
  closed: boolean
  can_add_channel: boolean
  /** Voit les réglages et tous les canaux. */
  owner: boolean
  can_manage: boolean
  can_leave: boolean
  members_create: boolean
  members_call: boolean
  members: string[]
  owners: string[]
  /** Équipe commune automatique ; vide : manuelle. */
  rule: { kind: RuleKind; departments: { id: string; name: string }[] } | null
  /** Membres placés par la règle : ils ne partent ni ne se retirent. */
  by_rule: string[]
  can_change_rule: boolean
  can_exclude: boolean
  // Ceux que la personne peut exclure : jamais le Président.
  excludable: string[]
}
export type ChannelLine = {
  id: string
  name: string
  general: boolean
  private: boolean
  closed: boolean
  members: number
  owners: string[]
}
/** Groupe quitté depuis 30 jours au plus : lisible jusqu'au départ, rien d'autre. */
export type FormerGroup = { id: string; name: string; left_at: string; until: string }
export type FormerMessage = {
  id: string
  seq: number
  author_id: string
  forwarded_author: string | null
  title: string | null
  body: string | null
  deleted: boolean
  at: string
  attachments: { id: string; name: string }[]
  card: Card | null
  options: string[]
}
/** Façon d'écrire et de lire, propre à la personne, sur tous ses appareils. */
export type ReadingPreferences = {
  /** Touche Entrée avec un vrai clavier ; au téléphone, elle va toujours à la ligne. */
  show_typing: boolean
  enter_sends: boolean
  density: 'airy' | 'compact'
  /** Où se placer en ouvrant une conversation. */
  opening: 'last_read' | 'newest'
  show_excerpt: boolean
  show_time: boolean
  /** Sections repliées de la liste. */
  folded: ('quick' | 'favorites' | 'talks')[]
}
export type Overview = {
  me: string
  can_create_group: boolean
  can_create_team: boolean
  /** Règles et pôles que la personne peut choisir. */
  team_rules: RuleKind[]
  rule_departments: { id: string; name: string }[]
  /** Personnes déjà placées par une règle, ou par un pôle (son identifiant). */
  rule_covers: Record<string, string[]>
  read_receipts: boolean
  preferences: ReadingPreferences
  push_key: string | null
  people: Contact[]
  teams: Team[]
  conversations: Line[]
  former: FormerGroup[]
  reports_to_handle: number
  /** Rappels arrivés, et envois prévus qui attendent une décision. */
  later: number
  /** Éléments non lus du fil d'activité. */
  activity: number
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
  /** Votes des seules personnes qui lisent encore la conversation, comptées dans `readers`. */
  options: { id: string; label: string; people: string[] }[]
  readers: number
  closed_at: string | null
}
export type Message = {
  id: string
  seq: number
  author_id: string
  /** Titre d'un ancien sujet de canal (ADR-0060). */
  title: string | null
  body: string | null
  deleted: boolean
  edited: boolean
  pinned: boolean
  /** Publié comme bandeau, encore en haut ou non. */
  banner: boolean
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
}
export type MessagePage = {
  messages: Message[]
  has_older: boolean
  has_newer: boolean
}
export type Tab = 'budget' | 'expenses' | 'documents'
export type Detail = {
  id: string
  participants: string[]
  can_write: boolean
  /** Faux dans un canal fermé : il reste tel qu'il est. */
  can_delete: boolean
  why_not: string | null
  can_change: boolean
  can_pin: boolean
  /** Fermer ou rouvrir ce canal. */
  can_close: boolean
  /** Propriétaires d'un canal privé. */
  owners: string[]
  /** Mentions de tous permises ici. */
  calls: Call[]
  pinned: Message[]
  /** Information générale en haut de la conversation. */
  banner: Message | null
  can_banner: boolean
  can_remove_banner: boolean
  /** Canal d'un pôle : le pôle, et les onglets ouverts à la personne. */
  department_id: string | null
  tabs: Tab[]
  /** Historique d'une conversation à deux, ouvert à ce groupe. */
  shared: { by: string; other: string; at: string } | null
}
/** Numéros du dernier message arrivé chez tous les autres, et lu par tous. */
export type Receipts = { arrived: number; read: number }
/** L'heure s'efface après 30 jours. */
export type MessageReader = { person_id: string; read_at: string | null }
export type Hit = {
  conversation_id: string
  message_id: string
  author_id: string
  title: string | null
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
    title: string | null
    body: string | null
    /** Textes d'avant une correction, dans les 30 jours d'avant le signalement. */
    replaced: { title: string | null; body: string | null; replaced_at: string }[]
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
    await call(`${BASE}${path}`, { signal, credentials: 'same-origin', headers }),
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
    const response = await call(`${BASE}${path}`, {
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
const earlier = (before?: number) => (before === undefined ? '' : `?before=${before}`)

export async function fetchOverview(passive = false, signal?: AbortSignal): Promise<Overview> {
  const asked = memoryAge()
  const found = await get<Overview>('', passive, signal)
  keep(BASE, found, asked)
  return found
}
/** La liste déjà lue, à montrer pendant sa relecture. */
export const knownOverview = () => peek(BASE) as Overview | undefined
export const fetchUnread = () => get<{ conversations: number }>('/unread', true)
export const fetchPresence = () => get<{ online: string[] }>('/presence', true)
export const fetchDetail = (id: string, passive = false) =>
  get<Detail>(`/conversations/${id}`, passive)
export const fetchMessages = (
  id: string,
  where: { before?: number; after?: number; around?: string } = {},
  passive = false,
) => {
  const query = new URLSearchParams(
    Object.entries(where).map(([key, value]) => [key, String(value)]),
  )
  return get<MessagePage>(`/conversations/${id}/messages?${query.toString()}`, passive)
}

// Une conversation déjà vue, ou sur laquelle la souris s'arrête, s'ouvre aussitôt : ses derniers
// messages sont en mémoire vive (`memory.ts`), et relus à l'ouverture.
type Opening = { page?: MessagePage; detail?: Detail }
const openingPath = (id: string) => `${BASE}/conversations/${id}#opening`
export const knownOpening = (id: string): Opening => (peek(openingPath(id)) ?? {}) as Opening
export function keepOpening(id: string, found: Opening, asked = memoryAge()): void {
  keep(openingPath(id), { ...knownOpening(id), ...found }, asked)
}
const preparing = new Set<string>()
export function prepareOpening(id: string): void {
  if (preparing.has(id) || knownOpening(id).page) return
  preparing.add(id)
  const asked = memoryAge()
  void Promise.all([fetchMessages(id, {}, true), fetchDetail(id, true)])
    .then(([page, detail]) => keepOpening(id, { page, detail }, asked))
    .catch(() => undefined)
    .finally(() => preparing.delete(id))
}

export const openDirect = (person: string) => send<Ref>('/direct', { person_id: person })
export const createGroup = (name: string, people: string[]) =>
  send<Ref>('/groups', { name: name.trim() || null, people })
export const extendConversation = (id: string, people: string[], share_history: boolean) =>
  send<Ref>(`/conversations/${id}/extend`, { people, share_history })
/** Renvoie le canal « Général » de l'équipe. */
export const createTeam = (
  name: string,
  people: string[],
  color: TeamColor,
  rule: Rule | null = null,
) => send<Ref>('/teams', { name, people, color, rule })
export const setTeamRule = (team: string, rule: Rule | null) =>
  send(`/teams/${team}/rule`, { rule })
export const fetchExclusions = (team: string) =>
  get<{ exclusions: Exclusion[] }>(`/teams/${team}/exclusions`)
export const excludeMember = (team: string, person: string, reason: string) =>
  send(`/teams/${team}/exclusions`, { person_id: person, reason })
export const readmitMember = (team: string, person: string) =>
  send(`/teams/${team}/exclusions/lift`, { person_id: person })
export const createChannel = (
  team: string,
  channel: { name: string; private: boolean; people: string[] },
) => send<Ref>(`/teams/${team}/channels`, channel)
export const changeTeam = (
  team: string,
  settings: { name?: string; color?: TeamColor; members_create?: boolean; members_call?: boolean },
) => send(`/teams/${team}/settings`, settings)
export const setTeamLogo = (team: string, file: string | null) =>
  send(`/teams/${team}/logo`, { file_id: file })
export const logoUrl = (team: Team) => `${BASE}/teams/${team.id}/logo?v=${team.logo}`
export const closeTeam = (team: string, closed: boolean) =>
  send(`/teams/${team}/closed`, { closed })
export const setTeamOwner = (team: string, person: string, owner: boolean) =>
  send(`/teams/${team}/owners`, { person_id: person, owner })
export const fetchChannels = (team: string) =>
  get<{ channels: ChannelLine[] }>(`/teams/${team}/channels`)
export const closeChannel = (id: string, closed: boolean) =>
  send(`/conversations/${id}/closed`, { closed })
export const setChannelOwner = (id: string, person: string, owner: boolean) =>
  send(`/conversations/${id}/owners`, { person_id: person, owner })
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
  state: { notify?: Notify; hidden?: boolean; pinned?: boolean; unread?: boolean },
) => thenRecount(send(`/conversations/${id}/state`, state))
// Lu parce que la conversation est affichée : pas une action qui prolonge la session.
export const markAllRead = () => thenRecount(send('/read'))
export const markRead = (id: string, seq: number) =>
  thenRecount(send(`/conversations/${id}/read`, { seq }, true))
export const fetchReceipts = (id: string) => get<Receipts>(`/conversations/${id}/receipts`, true)
export const fetchReaders = (message: string) =>
  get<{ readers: MessageReader[] }>(`/messages/${message}/readers`).then((r) => r.readers)
export const sayTyping = (id: string) => send(`/conversations/${id}/typing`)
export const sendMessage = (
  id: string,
  message: {
    body: string
    reply_to?: string | null
    attachments?: string[]
    priority?: Priority
    card?: { kind: CardKind; id: string }
  },
) => send<Message>(`/conversations/${id}/messages`, message)
/** Remplace le bandeau d'avant, qui reste dans la discussion et parmi les épinglés. */
export const publishBanner = (id: string, body: string) =>
  send<Message>(`/conversations/${id}/banner`, { body })
export const removeBanner = (message: string) => send(`/messages/${message}/banner/remove`)
export const createPoll = (id: string, question: string, options: string[]) =>
  send<Message>(`/conversations/${id}/polls`, { question, options })
export const votePoll = (id: string, option: string | null) =>
  send<Message>(`/messages/${id}/vote`, { option_id: option })
export const closePoll = (id: string) => send<Message>(`/messages/${id}/close-poll`)
export const forwardMessage = (id: string, conversation: string) =>
  send<Message>(`/messages/${id}/forward`, { conversation_id: conversation })
export const saveMessage = (id: string, saved: boolean) => send(`/messages/${id}/save`, { saved })
export const fetchSaved = () => get<{ messages: Hit[] }>('/saved')

export type Scheduled = {
  id: string
  conversation_id: string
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
  planned: { body: string; priority: Priority },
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

export type ActivityItem = {
  kind: 'mention' | 'everyone' | 'reply' | 'reaction' | 'added' | 'important' | 'pinned' | 'banner'
  at: string
  by: string
  conversation_id: string
  message_id: string | null
  excerpt: string | null
  /** Titre d'un ancien sujet. */
  title: string | null
  reaction: ReactionCode | null
  /** Arrivée dans une équipe. */
  team_id: string | null
  /** Arrivée dans un groupe qui relit l'historique de ma conversation à deux. */
  shared_history: boolean
  unread: boolean
}
export const fetchActivity = (passive = false) =>
  get<{ items: ActivityItem[] }>('/activity', passive)
export const readActivity = (until: string) => send('/activity/read', { until })

export type PersonCard = {
  id: string
  functions: { function: string; department: string | null }[]
  manager: string | null
  can_write: boolean
  /** Groupes et canaux privés que nous lisons tous les deux. */
  common: string[]
  teams: string[]
}
export const fetchCard = (person: string) => get<PersonCard>(`/people/${person}/card`)

export type SentFile = Attachment & {
  seq: number
  author_id: string
  at: string
  message_id: string
}
export const fetchFiles = (id: string, before?: number) =>
  get<{ files: SentFile[]; has_older: boolean }>(`/conversations/${id}/files${earlier(before)}`)
export const setReceipts = (on: boolean) => send('/preferences', { read_receipts: on })
export const savePreferences = (change: Partial<ReadingPreferences>) => send('/preferences', change)
type PastPage = { messages: FormerMessage[]; has_older: boolean }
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
