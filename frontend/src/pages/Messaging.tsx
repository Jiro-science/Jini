import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'

import { NotSignedInError, type Account } from '../api'
import Help from '../components/Help'
import Icon from '../components/Icon'
import { Light } from '../components/PageHeader'
import SearchBox from '../components/SearchBox'
import {
  fetchOverview,
  fetchPresence,
  searchMessages,
  type Contact,
  type Hit,
  type Line,
  type Overview,
} from '../messaging/api'
import { formatWhen } from '../messaging/dates'
import { currentPlace, openInMain, savePlace, type Display } from '../messaging/display'
import DisplayTools from '../messaging/DisplayTools'
import Former from '../messaging/Former'
import Later from '../messaging/Later'
import { useLive } from '../messaging/live'
import NewConversation from '../messaging/NewConversation'
import { FORMER, fullName, statusOf } from '../messaging/names'
import OwnMenu from '../messaging/OwnMenu'
import { Face } from '../messaging/people'
import Preferences from '../messaging/Preferences'
import Reports from '../messaging/Reports'
import Saved from '../messaging/Saved'
import StatusDialog from '../messaging/Status'
import { decodeMentions } from '../messaging/mentions'
import Thread from '../messaging/Thread'
import { matches } from '../search'

// Messagerie (SPEC §6.L) : la liste à gauche, la conversation à droite ; au téléphone, l'une puis
// l'autre. La conversation ouverte est dans l'ancre de l'adresse, jamais envoyée au serveur ; dans
// le panneau, l'adresse est celle de la page voisine.

type Window = 'former' | 'new' | 'preferences' | 'reports' | 'saved' | 'later' | 'status' | null

export default function Messaging({
  account,
  display = 'full',
  onClose,
}: {
  account: Account | null | undefined
  display?: Display
  /** Ferme le panneau. */
  onClose?: () => void
}) {
  const [overview, setOverview] = useState<Overview | null>(null)
  const [problem, setProblem] = useState<'signed-out' | 'error' | null>(null)
  const [chosen, setChosen] = useState(() => currentPlace(display))
  const [target, setTarget] = useState<string | null>(null)
  const [online, setOnline] = useState<ReadonlySet<string>>(new Set())
  const [open, setOpen] = useState<Window>(null)
  const timer = useRef<number | undefined>(undefined)

  const load = useCallback(
    (passive: boolean) =>
      fetchOverview(passive).then(
        (found) => {
          setOverview(found)
          setProblem(null)
        },
        (error: unknown) => setProblem(error instanceof NotSignedInError ? 'signed-out' : 'error'),
      ),
    [],
  )
  const refresh = useCallback(() => {
    // Plusieurs nouveautés d'un coup : une seule relecture.
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => void load(true), 500)
  }, [load])
  const loadPresence = useCallback(() => {
    fetchPresence()
      .then(({ online: ids }) => setOnline(new Set(ids)))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    void load(false)
    loadPresence()
    const move = () => {
      setTarget(null)
      setChosen(currentPlace(display))
    }
    // Notification touchée alors que la page est déjà ouverte.
    const opened = (event: MessageEvent<{ open?: string }>) => {
      if (event.data.open) window.location.hash = event.data.open
    }
    // Dans le panneau, l'ancre est à la page voisine.
    if (display === 'panel') return
    window.addEventListener('hashchange', move)
    navigator.serviceWorker?.addEventListener('message', opened)
    return () => {
      window.removeEventListener('hashchange', move)
      navigator.serviceWorker?.removeEventListener('message', opened)
    }
  }, [load, loadPresence, display])

  useLive(overview !== null, (event) => {
    if (event.kind === 'presence') loadPresence()
    else if (event.kind === 'resync') {
      loadPresence()
      refresh()
    } else if (event.kind !== 'typing' && event.kind !== 'read') refresh()
  })

  const people = useMemo(
    () => new Map(overview?.people.map((p): [string, Contact] => [p.id, p])),
    [overview],
  )
  const nameOf = useCallback(
    (id: string) => {
      const person = people.get(id)
      return person ? fullName(person) : FORMER
    },
    [people],
  )

  function choose(id: string | null, message: string | null = null, thread: string | null = null) {
    // Une entrée d'historique par conversation : « Retour » du téléphone revient à la liste.
    if (id !== chosen.conversation || thread !== chosen.thread)
      savePlace(display, { conversation: id, thread })
    setTarget(message)
    setChosen({ conversation: id, thread })
  }

  if (problem === 'signed-out')
    return (
      <main className="page">
        <h1>Messagerie</h1>
        <p className="notice" role="alert" data-testid="messaging-signed-out">
          Votre session est terminée. <a href="/sign-in">Se reconnecter</a>
        </p>
      </main>
    )
  if (!overview)
    return (
      <main className="page">
        <h1>Messagerie</h1>
        {problem ? (
          <p className="notice" role="alert">
            La messagerie ne répond pas. Réessayez dans un instant.
          </p>
        ) : (
          <p role="status">Chargement…</p>
        )}
      </main>
    )

  const line = overview.conversations.find((c) => c.id === chosen.conversation)
  const mine = people.get(overview.me)
  const handlesReports =
    overview.reports_to_handle > 0 ||
    account?.functions.includes('president') ||
    account?.capacities.includes('founder')

  const tools = <DisplayTools display={display} onClose={onClose} />
  const Frame = display === 'panel' ? 'div' : 'main'

  // Fenêtre à part : une fiche s'ouvre dans la page principale de Jini.
  function follow(event: MouseEvent<HTMLElement>) {
    const link = (event.target as Element).closest('a')
    const path = link?.getAttribute('href') ?? ''
    if (display !== 'window' || !/^\/(?!\/|api\/)/.test(path) || event.defaultPrevented) return
    event.preventDefault()
    openInMain(path)
  }

  return (
    <Frame
      className="messaging"
      data-display={display}
      data-open={line !== undefined}
      data-testid="messaging"
      onClick={follow}
    >
      <Light />
      <section className="conversations" aria-label="Conversations">
        <header className="conversations-head">
          <h1>
            Messagerie <Help section="messagerie" />
          </h1>
          {handlesReports && (
            <button
              type="button"
              className="icon-button"
              aria-label="Messages signalés"
              onClick={() => setOpen('reports')}
              data-testid="open-reports"
            >
              <Icon name="alert" />
              {overview.reports_to_handle > 0 && (
                <span className="count">{overview.reports_to_handle}</span>
              )}
            </button>
          )}
          <button
            type="button"
            className="icon-button strong"
            aria-label="Nouvelle conversation"
            onClick={() => setOpen('new')}
            data-testid="open-new"
          >
            <Icon name="plus" />
          </button>
          {display !== 'full' && tools}
        </header>
        <OwnMenu
          mine={mine}
          entries={[
            { id: 'status', label: 'Mon statut', icon: 'account', onOpen: () => setOpen('status') },
            { id: 'saved', label: 'Enregistrés', icon: 'bookmark', onOpen: () => setOpen('saved') },
            {
              id: 'later',
              label: 'À venir',
              icon: 'clock',
              count: overview.later,
              onOpen: () => setOpen('later'),
            },
            ...(overview.former.length > 0
              ? [
                  {
                    id: 'former',
                    label: 'Conversations quittées',
                    icon: 'messages' as const,
                    onOpen: () => setOpen('former'),
                  },
                ]
              : []),
            {
              id: 'preferences',
              label: 'Réglages',
              icon: 'settings',
              onOpen: () => setOpen('preferences'),
            },
          ]}
        />
        <Conversations
          overview={overview}
          chosen={chosen.conversation}
          people={people}
          nameOf={nameOf}
          online={online}
          onChoose={choose}
        />
      </section>
      {line ? (
        <Thread
          key={`${line.id}:${chosen.thread}`}
          line={line}
          overview={overview}
          people={people}
          nameOf={nameOf}
          online={online}
          target={target}
          root={chosen.thread}
          onThread={(root, message) => choose(line.id, message, root)}
          tools={tools}
          onOpen={(id) => void load(false).then(() => choose(id))}
          onBack={() => choose(null)}
          onChanged={refresh}
        />
      ) : (
        <div className="thread-none">
          {display === 'full' && tools}
          <p>
            {chosen.conversation
              ? "Cette conversation n'est pas ou plus accessible."
              : 'Choisissez une conversation, ou écrivez à quelqu’un.'}
          </p>
        </div>
      )}
      {open === 'new' && (
        <NewConversation
          overview={overview}
          onClose={() => setOpen(null)}
          onOpened={(id) => {
            setOpen(null)
            void load(false).then(() => choose(id))
          }}
        />
      )}
      {open === 'preferences' && (
        <Preferences overview={overview} onClose={() => setOpen(null)} onChanged={refresh} />
      )}
      {open === 'status' && (
        <StatusDialog
          status={mine?.status ?? null}
          onClose={() => setOpen(null)}
          onChanged={() => void load(false)}
        />
      )}
      {open === 'saved' && (
        <Saved
          nameOf={nameOf}
          titleOf={(id) => overview.conversations.find((c) => c.id === id)?.name ?? ''}
          onOpen={(hit) => {
            setOpen(null)
            choose(hit.conversation_id, hit.message_id, hit.thread_id)
          }}
          onClose={() => setOpen(null)}
        />
      )}
      {open === 'later' && (
        <Later
          nameOf={nameOf}
          titleOf={(id) => overview.conversations.find((c) => c.id === id)?.name ?? ''}
          onOpen={(hit) => {
            setOpen(null)
            choose(hit.conversation_id, hit.message_id, hit.thread_id)
          }}
          onClose={() => setOpen(null)}
          onChanged={refresh}
        />
      )}
      {open === 'former' && (
        <Former
          groups={overview.former}
          nameOf={nameOf}
          me={overview.me}
          onClose={() => setOpen(null)}
        />
      )}
      {open === 'reports' && (
        <Reports
          nameOf={nameOf}
          me={overview.me}
          onClose={() => setOpen(null)}
          onChanged={refresh}
        />
      )}
    </Frame>
  )
}

type Found = { hits: Hit[]; complete: boolean } | 'failed'

const recent = (a: Line, b: Line) => (b.last?.at ?? '').localeCompare(a.last?.at ?? '')

function Conversations({
  overview,
  chosen,
  people,
  nameOf,
  online,
  onChoose,
}: {
  overview: Overview
  chosen: string | null
  people: ReadonlyMap<string, Contact>
  nameOf: (id: string) => string
  online: ReadonlySet<string>
  onChoose: (id: string, message?: string | null, thread?: string | null) => void
}) {
  const [query, setQuery] = useState('')
  const [answer, setAnswer] = useState<{ query: string; found: Found } | null>(null)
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

  const lines = overview.conversations.filter((c) => !wanted || matches(wanted, c.name))
  const pinned = lines.filter((c) => c.pinned).sort(recent)
  const direct = lines.filter((c) => !c.pinned && c.kind !== 'channel').sort(recent)
  const byId = new Map(overview.conversations.map((c) => [c.id, c]))

  const list = (items: Line[]) => (
    <ul>
      {items.map((item) => (
        <li key={item.id}>
          <Entry
            line={item}
            current={item.id === chosen}
            person={people.get(item.person_id ?? '')}
            online={online.has(item.person_id ?? '')}
            me={overview.me}
            nameOf={nameOf}
            onClick={() => onChoose(item.id)}
          />
        </li>
      ))}
    </ul>
  )

  return (
    <>
      <div className="conversations-search">
        <SearchBox
          label="Chercher dans mes messages"
          value={query}
          onChange={setQuery}
          testId="message-search"
        />
      </div>
      <div className="conversations-list" data-testid="conversations">
        {pinned.length > 0 && (
          <section>
            <h2>En haut</h2>
            {list(pinned)}
          </section>
        )}
        {(direct.length > 0 || !wanted) && (
          <section>
            <h2>Messages</h2>
            {direct.length === 0 ? (
              <p className="discreet">
                Aucune conversation pour l'instant. Le bouton « + » en ouvre une.
              </p>
            ) : (
              list(direct)
            )}
          </section>
        )}
        {overview.teams.map((team) => {
          const channels = lines.filter((c) => c.team_id === team.id && !c.pinned)
          return (
            channels.length > 0 && (
              <section key={team.id}>
                <h2>{team.name}</h2>
                {list(channels.sort((a, b) => Number(b.general) - Number(a.general)))}
              </section>
            )
          )
        })}
        {wanted.length >= 2 && (
          <section aria-live="polite">
            <h2>Dans les messages</h2>
            {found === null && <p className="discreet">Recherche…</p>}
            {found === 'failed' && <p className="discreet">La recherche n'a pas abouti.</p>}
            {found && found !== 'failed' && (
              <>
                {found.hits.length === 0 && <p className="discreet">Aucun message trouvé.</p>}
                <ul>
                  {found.hits.map((hit) => (
                    <li key={hit.message_id}>
                      <button
                        type="button"
                        className="conversation"
                        onClick={() => onChoose(hit.conversation_id, hit.message_id, hit.thread_id)}
                        data-testid="search-hit"
                      >
                        <span className="conversation-main">
                          <strong>{byId.get(hit.conversation_id)?.name}</strong>
                          <span>
                            {nameOf(hit.author_id)} : {hit.excerpt}
                          </span>
                        </span>
                        <small>{formatWhen(hit.at)}</small>
                      </button>
                    </li>
                  ))}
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

function Entry({
  line,
  current,
  person,
  online,
  me,
  nameOf,
  onClick,
}: {
  line: Line
  current: boolean
  person: Contact | undefined
  online: boolean
  me: string
  nameOf: (id: string) => string
  onClick: () => void
}) {
  const last = line.last
  const status = statusOf(person)
  const unread = line.unread + line.threads_unread
  const waiting = unread > 0 || line.marked_unread
  const text = last
    ? last.excerpt
      ? decodeMentions(last.excerpt, nameOf).text
      : last.has_files
        ? 'Fichier joint'
        : last.has_card
          ? 'Élément de Jini partagé'
          : 'Message supprimé'
    : 'Aucun message'
  const author =
    last &&
    (last.author_id === me
      ? 'Vous : '
      : line.kind === 'direct'
        ? ''
        : `${nameOf(last.author_id)} : `)
  return (
    <button
      type="button"
      className={waiting ? 'conversation waiting' : 'conversation'}
      aria-current={current ? 'true' : undefined}
      onClick={onClick}
      data-testid="conversation"
    >
      {line.kind === 'direct' ? (
        <Face person={person} online={online} />
      ) : (
        <span className="portrait neutral" aria-hidden>
          {line.kind === 'group' ? line.name.slice(0, 1).toUpperCase() : '#'}
        </span>
      )}
      <span className="conversation-main">
        <strong>
          {line.name}
          {status && <small className="person-status">{status}</small>}
        </strong>
        <span>
          {author}
          {text}
        </span>
      </span>
      <span className="conversation-side">
        {last && <small>{formatWhen(last.at)}</small>}
        {line.muted && <Icon name="muted" />}
        {unread > 0 ? (
          <span className={line.muted && line.mentions === 0 ? 'count quiet' : 'count'}>
            {line.mentions > 0 && '@'}
            {unread}
            <span className="sr-only"> non lus</span>
          </span>
        ) : (
          line.marked_unread && (
            <span className="count" data-testid="marked-unread">
              <span className="sr-only">Non lue</span>
            </span>
          )
        )}
      </span>
    </button>
  )
}
