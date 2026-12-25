import { memo, useEffect, useState, type ReactNode } from 'react'

import Icon from '../components/Icon'
import SearchBox from '../components/SearchBox'
import { matches } from '../search'
import {
  openDirect,
  prepareOpening,
  searchMessages,
  type Contact,
  type Hit,
  type Line,
  type Overview,
  type ReadingPreferences,
} from './api'
import { formatWhen } from './dates'
import { failureOf } from './failure'
import { withoutMarks } from './markup'
import { excerptOf } from './mentions'
import { fullName, statusOf } from './names'
import { Face, PersonFace, PersonName } from './people'
import { foldSections, usePreferences } from './prefs'
import { useGrowing, useSteady } from './steady'
import TypingDots from './TypingDots'

type Found = { hits: Hit[]; complete: boolean } | 'failed'
type Filter = 'all' | 'unread' | 'mentions' | 'groups' | 'channels'

const FILTERS: Record<Filter, string> = {
  all: 'Tout',
  unread: 'Non lus',
  mentions: 'Mentions',
  groups: 'Groupes',
  channels: 'Canaux',
}

const recent = (a: Line, b: Line) => (b.last?.at ?? '').localeCompare(a.last?.at ?? '')

function kept(line: Line, filter: Filter): boolean {
  if (filter === 'mentions') return line.mentions > 0
  if (filter === 'groups') return line.kind === 'group'
  if (line.hidden || line.closed) return false
  if (filter === 'unread') return line.unread > 0 || line.marked_unread
  if (filter === 'channels') return line.kind === 'channel'
  // Un canal où rien ne s'est dit reste dans son équipe.
  return line.kind !== 'channel' || line.last !== null || line.pinned
}

/** Discussions : toutes les conversations, une seule recherche et des filtres. */
export default function Talks({
  overview,
  chosen,
  people,
  nameOf,
  online,
  typingIn,
  onChoose,
  onOpened,
  quick,
}: {
  overview: Overview
  chosen: string | null
  people: ReadonlyMap<string, Contact>
  nameOf: (id: string) => string
  online: ReadonlySet<string>
  /** Qui écrit en ce moment dans une conversation. */
  typingIn: (id: string) => string[]
  onChoose: (id: string, message?: string | null, thread?: string | null) => void
  /** Une conversation à deux qui vient peut-être de naître. */
  onOpened: (id: string) => void
  /** Vues rapides, au-dessus des conversations. */
  quick?: ReactNode
}) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [answer, setAnswer] = useState<{ query: string; found: Found } | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const wanted = query.trim()
  // Seulement la réponse à ce qui est écrit maintenant.
  const found = answer?.query === wanted ? answer.found : null

  useEffect(() => {
    if (wanted.length < 2) return
    let current = true
    const wait = window.setTimeout(() => {
      searchMessages(wanted)
        .then((result) => current && setAnswer({ query: wanted, found: result }))
        .catch(() => current && setAnswer({ query: wanted, found: 'failed' }))
    }, 400)
    return () => {
      current = false
      window.clearTimeout(wait)
    }
  }, [wanted])

  const byId = new Map(overview.conversations.map((c) => [c.id, c]))
  const teamName = new Map(overview.teams.map((t) => [t.id, t.name]))
  const titleOf = (line: Line) =>
    [line.name, line.team_id && teamName.get(line.team_id)].filter(Boolean).join(' · ')

  // En cherchant, « Tout » veut dire tout : canaux masqués, fermés et vides compris.
  const lines = overview.conversations
    .filter((c) => (wanted && filter === 'all' ? true : kept(c, filter)))
    .filter((c) => !wanted || matches(wanted, titleOf(c)))
    .sort(recent)
  const pinned = lines.filter((c) => c.pinned)
  const others = lines.filter((c) => !c.pinned)
  const persons =
    wanted && filter === 'all'
      ? overview.people.filter(
          (p) => p.member && p.id !== overview.me && matches(wanted, fullName(p)),
        )
      : []
  const hits =
    found && found !== 'failed'
      ? found.hits.filter((hit) => {
          const line = byId.get(hit.conversation_id)
          return line && (filter === 'all' || kept(line, filter))
        })
      : []

  const open = useSteady((id: string) => onChoose(id))
  const [shown, mark] = useGrowing(lines.length)
  const list = (items: Line[], first = items.length) => (
    <ul>
      {items.slice(0, first).map((item) => (
        <li key={item.id}>
          <Entry
            line={item}
            title={titleOf(item)}
            current={item.id === chosen}
            person={people.get(item.person_id ?? '')}
            online={online.has(item.person_id ?? '')}
            typing={typingLabel(item, typingIn(item.id), nameOf)}
            me={overview.me}
            nameOf={nameOf}
            onOpen={open}
          />
        </li>
      ))}
      {/* Une nouvelle marque à chaque tranche : tenu tout en bas, on reçoit quand même la suite. */}
      {first < items.length && <li key={`more-${first}`} ref={mark} className="more-below" />}
    </ul>
  )

  return (
    <>
      <div className="conversations-search">
        <SearchBox
          label="Chercher une personne, une discussion, un message"
          placeholder="Chercher"
          value={query}
          onChange={setQuery}
          testId="message-search"
        />
        <div className="filters" role="group" aria-label="Filtrer">
          {(Object.keys(FILTERS) as Filter[]).map((name) => (
            <button
              key={name}
              type="button"
              className="chip"
              aria-pressed={filter === name}
              onClick={() => setFilter(name)}
              data-testid={`filter-${name}`}
            >
              {FILTERS[name]}
            </button>
          ))}
        </div>
      </div>
      <div className="conversations-list" data-testid="conversations">
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        {persons.length > 0 && (
          <section>
            <h2>Personnes</h2>
            <ul>
              {persons.map((person) => (
                <li key={person.id} className="person-found" data-testid="person-found">
                  <PersonFace person={person} online={online.has(person.id)} />
                  <span className="conversation-main">
                    <PersonName id={person.id} name={fullName(person)} />
                    {statusOf(person) && <span>{statusOf(person)}</span>}
                  </span>
                  {person.contact && (
                    <button
                      type="button"
                      onClick={() => {
                        setFailure(null)
                        openDirect(person.id).then(
                          ({ id }) => onOpened(id),
                          (error: unknown) => setFailure(failureOf(error)),
                        )
                      }}
                      data-testid="person-write"
                    >
                      Écrire
                      <span className="sr-only"> à {fullName(person)}</span>
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
        {quick && !wanted && filter === 'all' && (
          <Fold id="quick" title="Vues rapides">
            {quick}
          </Fold>
        )}
        {wanted ? (
          lines.length > 0 && (
            <section>
              <h2>Discussions</h2>
              {list(lines, shown)}
            </section>
          )
        ) : (
          <>
            {(pinned.length > 0 || (filter === 'all' && others.length > 0)) && (
              <Fold id="favorites" title="Favoris" empty={pinned.length === 0}>
                {pinned.length > 0 ? (
                  list(pinned)
                ) : (
                  <p className="favorites-none">
                    <Icon name="star" />
                    Épinglez une conversation pour la garder ici
                  </p>
                )}
              </Fold>
            )}
            {others.length > 0 && (
              <Fold id="talks" title="Conversations">
                {list(others, shown)}
              </Fold>
            )}
          </>
        )}
        {lines.length === 0 && !wanted && (
          <p className="discreet">
            {filter === 'all'
              ? "Aucune conversation pour l'instant. Le crayon, en haut, en ouvre une."
              : 'Rien ici.'}
          </p>
        )}
        {wanted.length >= 2 && (
          <section aria-live="polite">
            <h2>Messages</h2>
            {found === null && <p className="discreet">Recherche…</p>}
            {found === 'failed' && <p className="discreet">La recherche n'a pas abouti.</p>}
            {found && found !== 'failed' && (
              <>
                {hits.length === 0 && <p className="discreet">Aucun message trouvé.</p>}
                <ul>
                  {hits.map((hit) => {
                    const line = byId.get(hit.conversation_id)
                    return (
                      <li key={hit.message_id}>
                        <button
                          type="button"
                          className="conversation"
                          onClick={() => onChoose(hit.conversation_id, hit.message_id)}
                          data-testid="search-hit"
                        >
                          <span className="conversation-main">
                            <strong>{line && titleOf(line)}</strong>
                            <span>
                              {nameOf(hit.author_id)} : {hit.title && <b>{hit.title} : </b>}
                              {withoutMarks(hit.excerpt)}
                            </span>
                          </span>
                          <small>{formatWhen(hit.at)}</small>
                        </button>
                      </li>
                    )
                  })}
                </ul>
                {!found.complete && (
                  <p className="discreet">
                    Seuls les messages les plus récents sont montrés. Précisez votre recherche.
                  </p>
                )}
              </>
            )}
          </section>
        )}
      </div>
    </>
  )
}

/** Une partie de la liste, qui se replie ; le choix reste sur cet appareil. */
function Fold({
  id,
  title,
  empty = false,
  children,
}: {
  id: ReadingPreferences['folded'][number]
  title: string
  empty?: boolean
  children: ReactNode
}) {
  const { folded } = usePreferences()
  const open = !folded.includes(id)
  return (
    <section className="talk-section" data-empty={empty || undefined}>
      <h2>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => foldSections(open ? [...folded, id] : folded.filter((f) => f !== id))}
          data-testid={`fold-${id}`}
        >
          <Icon name="chevron" />
          {title}
        </button>
      </h2>
      {open && children}
    </section>
  )
}

/** Non lus d'une conversation ou d'une équipe. */
export function Unread({ line }: { line: Line }) {
  const unread = line.unread
  if (unread > 0)
    return (
      <span className={line.notify === 'none' && line.mentions === 0 ? 'count quiet' : 'count'}>
        {line.mentions > 0 && '@'}
        {unread}
        <span className="sr-only"> non lus</span>
      </span>
    )
  if (!line.marked_unread) return null
  return (
    <span className="count" data-testid="marked-unread">
      <span className="sr-only">Non lue</span>
    </span>
  )
}

function typingLabel(line: Line, typing: string[], nameOf: (id: string) => string): string {
  if (typing.length === 0) return ''
  if (line.kind === 'direct') return 'Écrit…'
  return typing.length === 1
    ? `${nameOf(typing[0] ?? '')} écrit…`
    : `${typing.length} personnes écrivent…`
}

// La souris s'arrête sur une conversation : ses messages arrivent avant le clic.
let resting: number | undefined
function pause(id: string | null): void {
  window.clearTimeout(resting)
  if (id) resting = window.setTimeout(prepareOpening, 90, id)
}

const Entry = memo(function Entry({
  line,
  title,
  current,
  person,
  online,
  typing,
  me,
  nameOf,
  onOpen,
}: {
  line: Line
  title: string
  current: boolean
  person: Contact | undefined
  online: boolean
  /** « … écrit » ; vide si personne n'écrit. */
  typing: string
  me: string
  nameOf: (id: string) => string
  onOpen: (id: string) => void
}) {
  const last = line.last
  const { show_excerpt: excerpt, show_time: time } = usePreferences()
  const status = statusOf(person)
  const waiting = line.unread > 0 || line.marked_unread
  const text = last
    ? last.excerpt
      ? excerptOf(last.excerpt, nameOf)
      : last.has_files
        ? 'Fichier joint'
        : last.has_card
          ? 'Élément de Jini partagé'
          : 'Message supprimé'
    : 'Aucun message'
  const author =
    last &&
    (last.author_id === me
      ? 'Vous : '
      : line.kind === 'direct'
        ? ''
        : `${nameOf(last.author_id)} : `)
  return (
    <button
      type="button"
      className={waiting ? 'conversation waiting' : 'conversation'}
      aria-current={current ? 'true' : undefined}
      onClick={() => onOpen(line.id)}
      onPointerEnter={(event) => event.pointerType === 'mouse' && pause(line.id)}
      onPointerLeave={() => pause(null)}
      onPointerDown={() => prepareOpening(line.id)}
      data-testid="conversation"
    >
      {line.kind === 'direct' ? (
        <Face person={person} online={online} />
      ) : (
        <span className="portrait neutral" aria-hidden>
          <Icon name={line.kind === 'group' ? 'people' : line.private ? 'lock' : 'hash'} />
        </span>
      )}
      <span className="conversation-main">
        <strong>
          {title}
          {status && <small className="person-status">{status}</small>}
        </strong>
        {typing ? (
          <span className="conversation-typing" data-testid="conversation-typing">
            <TypingDots />
            {typing}
          </span>
        ) : (
          excerpt && (
            <span>
              {author}
              {text}
            </span>
          )
        )}
      </span>
      <span className="conversation-side">
        {last && time && <small>{formatWhen(last.at)}</small>}
        {line.notify === 'none' && <Icon name="muted" />}
        <Unread line={line} />
      </span>
    </button>
  )
})
