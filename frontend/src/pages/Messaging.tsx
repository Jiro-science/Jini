import { useCallback, useEffect, useRef, useState, type MouseEvent } from 'react'

import { NotSignedInError, type Account } from '../api'
import Help from '../components/Help'
import Icon from '../components/Icon'
import { Light } from '../components/PageHeader'
import Activity from '../messaging/Activity'
import {
  fetchOverview,
  knownOverview,
  fetchPresence,
  markAllRead,
  type Contact,
  type Line,
  type Overview,
  type ReadingPreferences,
} from '../messaging/api'
import { currentPlace, openInMain, savePlace, type Display } from '../messaging/display'
import DisplayTools from '../messaging/DisplayTools'
import Former from '../messaging/Former'
import Later from '../messaging/Later'
import { useLive, useReread } from '../messaging/live'
import Menu, { type MenuEntry } from '../messaging/Menu'
import NewConversation from '../messaging/NewConversation'
import { FORMER, fullName } from '../messaging/names'
import OwnMenu from '../messaging/OwnMenu'
import Preferences from '../messaging/Preferences'
import {
  foldSections,
  preferencesMark,
  receivePreferences,
  usePreferences,
} from '../messaging/prefs'
import { OpenCard } from '../messaging/profile'
import ProfileCard from '../messaging/ProfileCard'
import Reports from '../messaging/Reports'
import Saved from '../messaging/Saved'
import { creatable, type Start } from '../messaging/start'
import StatusDialog from '../messaging/Status'
import Talks from '../messaging/Talks'
import { TeamChannels, TeamGrid } from '../messaging/Teams'
import TeamSettings from '../messaging/TeamSettings'
import Thread from '../messaging/Thread'
import { share } from '../messaging/steady'
import { useTyping } from '../messaging/typing'
import Waiting from '../components/Waiting'
import '../bubbles.css'

// Messagerie (SPEC §6.L) : la liste à gauche, la conversation à droite ; au téléphone, l'une puis
// l'autre. La conversation ouverte est dans l'ancre de l'adresse, jamais envoyée au serveur ; dans
// le panneau, l'adresse est celle de la page voisine.

type Window = 'former' | 'preferences' | 'reports' | 'saved' | 'later' | 'status' | 'team' | null
type Section = 'talks' | 'teams' | 'activity'
const SECTIONS: Record<Section, string> = {
  talks: 'Discussions',
  teams: 'Équipes',
  activity: 'Activité',
}

const byId = (contacts: readonly Contact[] | undefined): ReadonlyMap<string, Contact> =>
  new Map(contacts?.map((p): [string, Contact] => [p.id, p]))
const sameItems = (
  contacts: readonly Contact[] | undefined,
  people: ReadonlyMap<string, Contact>,
): boolean =>
  (contacts?.length ?? 0) === people.size &&
  (contacts?.every((p) => people.get(p.id) === p) ?? true)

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
  const [overview, setOverview] = useState<Overview | null>(() => knownOverview() ?? null)
  const [problem, setProblem] = useState<'signed-out' | 'error' | null>(null)
  const [chosen, setChosen] = useState(() => currentPlace(display).conversation)
  const [target, setTarget] = useState(() => currentPlace(display).message)
  const [online, setOnline] = useState<ReadonlySet<string>>(new Set())
  const [open, setOpen] = useState<Window>(null)
  const [section, setSection] = useState<Section>('talks')
  const [teamId, setTeamId] = useState<string | null>(null)
  const [creating, setCreating] = useState<Start | null>(null)
  const [card, setCard] = useState<string | null>(null)
  // Change quand un message précis est demandé, même dans la conversation déjà ouverte.
  const [turn, setTurn] = useState(0)
  const { density, folded } = usePreferences()
  const timer = useRef<number | undefined>(undefined)

  const read = useCallback((passive: boolean) => {
    const mark = preferencesMark()
    return fetchOverview(passive).then(
      (found) => {
        receivePreferences(found.preferences, mark)
        setOverview((before) =>
          before
            ? {
                ...found,
                people: share(before.people, found.people),
                conversations: share(before.conversations, found.conversations),
              }
            : found,
        )
        setProblem(null)
      },
      (error: unknown) => {
        setProblem(error instanceof NotSignedInError ? 'signed-out' : 'error')
        throw error
      },
    )
  }, [])
  const load = useCallback((passive: boolean) => read(passive).catch(() => undefined), [read])
  // Une relecture ratée recommence toute seule : la liste ne reste pas figée.
  const keepUp = useReread(() => read(true))
  const refresh = useCallback(() => {
    // Plusieurs nouveautés d'un coup : une seule relecture.
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(keepUp, 500)
  }, [keepUp])
  const loadPresence = useCallback(() => {
    fetchPresence()
      .then(({ online: ids }) => setOnline(new Set(ids)))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    read(false).catch(refresh)
    loadPresence()
    const move = () => {
      const place = currentPlace(display)
      setTarget(place.message)
      setTurn((n) => n + 1)
      setChosen(place.conversation)
      if (place.conversation && covered.current) setSection('talks')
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
  }, [read, refresh, loadPresence, display])

  useLive(overview !== null, (event) => {
    if (event.kind === 'presence') loadPresence()
    else if (event.kind === 'resync') {
      loadPresence()
      refresh()
    } else if (event.kind !== 'typing' && event.kind !== 'read') refresh()
  })

  const typingIn = useTyping(overview !== null, overview?.me)

  // La même tant que personne n'a changé : les bulles ne se redessinent pas à chaque nouveauté.
  const contacts = overview?.people
  const [people, setPeople] = useState(() => byId(contacts))
  if (!sameItems(contacts, people)) setPeople(byId(contacts))
  const team = overview?.teams.find((t) => t.id === teamId)
  // Les tuiles prennent toute la largeur : la conversation ne s'affiche pas à côté, donc ne se lit
  // pas à l'insu de la personne.
  const tiles = section === 'teams' && !team && open !== 'preferences'
  const covered = useRef(tiles)
  useEffect(() => {
    covered.current = tiles
  }, [tiles])
  const nameOf = useCallback(
    (id: string) => {
      const person = people.get(id)
      return person ? fullName(person) : FORMER
    },
    [people],
  )

  /** Lue, ou toutes si `null` : le nombre s'efface sans attendre le serveur. */
  const markSeen = useCallback((id: string | null) => {
    setOverview(
      (before) =>
        before && {
          ...before,
          conversations: before.conversations.map((c) =>
            (id === null || c.id === id) && (c.unread > 0 || c.marked_unread)
              ? { ...c, unread: 0, mentions: 0, marked_unread: false }
              : c,
          ),
        },
    )
  }, [])

  function choose(id: string | null, message: string | null = null) {
    // Une entrée d'historique par conversation : « Retour » du téléphone revient à la liste.
    if (id !== chosen) savePlace(display, id)
    setTarget(message)
    // Les préférences occupent la place de la conversation.
    if (open === 'preferences') setOpen(null)
    if (message) setTurn((n) => n + 1)
    setChosen(id)
    if (id && tiles) reveal(overview?.conversations.find((c) => c.id === id))
  }

  /** Les équipes prennent toute la largeur : place à la conversation, dans son équipe ou parmi les
   * discussions. */
  function reveal(line: Line | undefined) {
    setTeamId(line?.team_id ?? null)
    setSection(line?.team_id ? 'teams' : 'talks')
  }

  /** Une conversation qui vient de naître, ou une équipe avec son canal « Général ». */
  function openNew(id: string, start: Start | null = null) {
    setCreating(null)
    setCard(null)
    void fetchOverview().then(
      (found) => {
        setOverview(found)
        choose(id)
        // Après `choose`, qui ne connaît que la liste d'avant.
        if (tiles || start?.mode === 'team' || start?.mode === 'channel')
          reveal(found.conversations.find((c) => c.id === id))
      },
      () => setProblem('error'),
    )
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
          <Waiting />
        )}
      </main>
    )

  const line = overview.conversations.find((c) => c.id === chosen)
  const mine = people.get(overview.me)
  const shownPerson = card ? people.get(card) : undefined
  const teamsWaiting = overview.conversations.some(
    (c) => c.kind === 'channel' && !c.hidden && c.mentions > 0,
  )
  const handlesReports =
    overview.reports_to_handle > 0 ||
    account?.functions.includes('president') ||
    account?.capacities.includes('founder')

  const sections: ReadingPreferences['folded'] = [
    ...(handlesReports ? (['quick'] as const) : []),
    'favorites',
    'talks',
  ]
  const allFolded = sections.every((s) => folded.includes(s))
  const NEW = {
    people: { label: 'Nouveau message', help: 'À une personne ou à un groupe', icon: 'messages' },
    channel: { label: 'Nouveau canal', help: 'Dans une de vos équipes', icon: 'hash' },
    team: { label: 'Nouvelle équipe', help: 'Avec ses membres et ses canaux', icon: 'people' },
  } as const
  const more: MenuEntry[] = [
    {
      key: 'read',
      label: 'Tout marquer comme lu',
      mark: <Icon name="check" />,
      onChoose: () => {
        markSeen(null)
        void markAllRead().then(
          () => load(false),
          () => {
            // Pas enregistré : les nombres reviennent, avec un avis.
            void load(false).then(() => setProblem('error'))
          },
        )
      },
    },
    ...(section === 'talks'
      ? [
          {
            key: 'fold',
            label: allFolded ? 'Déplier toutes les sections' : 'Réduire toutes les sections',
            mark: <Icon name="list" />,
            onChoose: () => foldSections(allFolded ? [] : sections),
          },
        ]
      : []),
    {
      key: 'preferences',
      label: 'Préférences de la messagerie',
      mark: <Icon name="settings" />,
      onChoose: () => setOpen('preferences'),
    },
  ]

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
    <OpenCard.Provider value={setCard}>
      <Frame
        className="messaging"
        data-display={display}
        data-tiles={tiles}
        data-open={(line !== undefined && !tiles) || open === 'preferences'}
        data-density={density}
        data-testid="messaging"
        onClick={follow}
      >
        <Light />
        <section className="conversations" aria-label="Conversations">
          <header className="conversations-head">
            <h1>
              Messagerie <Help section="messagerie" />
            </h1>
            <Menu
              label="Autres actions"
              title="Autres actions"
              className="icon-button"
              entries={more}
              testId="messaging-more"
            >
              <Icon name="more" />
            </Menu>
            <Menu
              label="Nouvelle conversation"
              title="Nouvelle conversation"
              className="icon-button new-button"
              entries={creatable(overview).map((mode) => ({
                key: mode,
                label: NEW[mode].label,
                help: NEW[mode].help,
                mark: <Icon name={NEW[mode].icon} />,
                onChoose: () => setCreating({ mode }),
              }))}
              testId="open-new"
            >
              <Icon name="write" />
              <Icon name="chevron" />
            </Menu>
            {(display !== 'full' || tiles) && tools}
          </header>
          <OwnMenu
            mine={mine}
            entries={[
              ...(mine && !mine.photo
                ? [
                    {
                      id: 'photo',
                      label: 'Ajouter ma photo',
                      icon: 'camera' as const,
                      href: '/account',
                    },
                  ]
                : []),
              {
                id: 'status',
                label: 'Mon statut',
                icon: 'account',
                onOpen: () => setOpen('status'),
              },
              {
                id: 'saved',
                label: 'Enregistrés',
                icon: 'bookmark',
                onOpen: () => setOpen('saved'),
              },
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
            ]}
          />
          <div className="sections" role="group" aria-label="Messagerie">
            {(Object.keys(SECTIONS) as Section[]).map((name) => (
              <button
                key={name}
                type="button"
                aria-pressed={section === name}
                onClick={() => {
                  // « Équipes » déjà ouvert : retour à toutes les équipes.
                  if (name === 'teams' && section === 'teams') setTeamId(null)
                  setSection(name)
                }}
                data-testid={`section-${name}`}
              >
                {SECTIONS[name]}
                {name === 'activity' && overview.activity > 0 && (
                  <span className="count">
                    {overview.activity}
                    <span className="sr-only"> non lus</span>
                  </span>
                )}
                {name === 'teams' && teamsWaiting && (
                  <span className="count dot">
                    <span className="sr-only">On vous y mentionne</span>
                  </span>
                )}
              </button>
            ))}
          </div>
          {section === 'talks' && (
            <Talks
              overview={overview}
              chosen={chosen}
              people={people}
              nameOf={nameOf}
              online={online}
              typingIn={typingIn}
              onChoose={choose}
              onOpened={openNew}
              quick={
                handlesReports && (
                  <button
                    type="button"
                    className="quick-view"
                    onClick={() => setOpen('reports')}
                    data-testid="open-reports"
                  >
                    <Icon name="flag" />
                    Messages signalés
                    {overview.reports_to_handle > 0 && (
                      <span className="count alert">{overview.reports_to_handle}</span>
                    )}
                  </button>
                )
              }
            />
          )}
          {tiles && (
            <TeamGrid
              overview={overview}
              people={people}
              onTeam={setTeamId}
              onNew={() => setCreating({ mode: 'team' })}
            />
          )}
          {section === 'teams' && team && (
            <TeamChannels
              key={team.id}
              team={team}
              overview={overview}
              people={people}
              online={online}
              chosen={chosen}
              onChoose={choose}
              onBack={() => setTeamId(null)}
              onSettings={() => setOpen('team')}
              onNew={() => setCreating({ mode: 'channel', team: team.id })}
              onChanged={() => load(false)}
            />
          )}
          {section === 'activity' && (
            <Activity
              overview={overview}
              people={people}
              nameOf={nameOf}
              onOpen={choose}
              onRead={() => void load(false)}
            />
          )}
        </section>
        {open === 'preferences' ? (
          <Preferences overview={overview} onClose={() => setOpen(null)} onChanged={refresh} />
        ) : tiles ? null : line ? (
          <Thread
            key={`${line.id}:${turn}`}
            line={line}
            overview={overview}
            people={people}
            nameOf={nameOf}
            online={online}
            typing={typingIn(line.id)}
            target={target}
            vault={account?.permissions.includes('vault.use') ?? false}
            tools={tools}
            onOpen={openNew}
            onBack={() => choose(null)}
            onChanged={refresh}
            onRead={markSeen}
          />
        ) : (
          <div className="thread-none">
            {display === 'full' && tools}
            <p>
              {chosen
                ? "Cette conversation n'est pas ou plus accessible."
                : 'Choisissez une conversation, ou écrivez à quelqu’un.'}
            </p>
          </div>
        )}
        {creating && (
          <NewConversation
            overview={overview}
            start={creating}
            onClose={() => setCreating(null)}
            onOpened={(id, mode) =>
              openNew(id, overview.conversations.some((c) => c.id === id) ? null : { mode })
            }
          />
        )}
        {open === 'team' && team && (
          <TeamSettings
            key={team.id}
            team={team}
            overview={overview}
            people={people}
            nameOf={nameOf}
            onClose={() => setOpen(null)}
            onLeft={() => {
              setOpen(null)
              setTeamId(null)
              void load(false)
            }}
            onChanged={() => load(false)}
          />
        )}
        {shownPerson && (
          <ProfileCard
            key={shownPerson.id}
            person={shownPerson}
            overview={overview}
            online={online.has(shownPerson.id)}
            directory={account?.permissions.includes('directory.read') ?? false}
            onPerson={setCard}
            onOpened={openNew}
            onClose={() => setCard(null)}
          />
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
              choose(hit.conversation_id, hit.message_id)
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
              choose(hit.conversation_id, hit.message_id)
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
    </OpenCard.Provider>
  )
}
