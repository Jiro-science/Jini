import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from 'react'

import { signOut, type Account, type Todo } from '../api'
import { capacityLabel, functionLabel } from '../labels'
import { GROUPS, MENU, PARTS, visibleEntries, type MenuEntry } from '../menu'
import { find } from '../search'
import Avatar from './Avatar'
import Dialog from './Dialog'
import Icon, { Subject, type IconName } from './Icon'
import Popover from './Popover'
import Toast from './Toast'
import SearchBox from './SearchBox'
import { go } from '../navigation'
import { of } from '../format'

const TodoList = lazy(() => import('../pages/Todo'))

/**
 * Cadre commun des pages : à gauche (en haut sur téléphone), la marque et les rubriques permises
 * (le serveur reste seul juge) ; à droite, la page. Hors session, seule la marque s'affiche.
 * `expenseCount` : les tâches qui portent sur une dépense, rappelées dans le menu.
 * `account` : undefined pendant la lecture, null hors session.
 */
export default function Shell({
  path,
  account,
  todo,
  expenseCount,
  unreadCount,
  rail = false,
  aside,
  onMessaging,
  children,
}: {
  path: string
  account: Account | null | undefined
  /** Ce qui attend la personne : la cloche ; null pendant la lecture. */
  todo: Todo | null
  expenseCount: number
  unreadCount: number
  /** Messagerie en plein écran : le menu se réduit à des icônes. */
  rail?: boolean
  /** Messagerie en panneau, à droite de la page. */
  aside?: ReactNode
  /** « Messagerie » du menu : vrai si elle s'est ouverte autrement que par le lien. */
  onMessaging?: () => boolean
  children: ReactNode
}) {
  // Une seule structure dans les deux cas : la page garde sa place, donc ce qui y est déjà saisi,
  // quand la réponse sur la session arrive.
  const signedOut = account === null
  return (
    <div
      className={signedOut ? 'shell-public' : 'shell'}
      data-rail={rail || undefined}
      data-aside={aside ? true : undefined}
      onClick={(event) => {
        const link = (event.target as Element).closest('a')
        if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey) return
        if (link?.getAttribute('href') === '/messagerie' && onMessaging?.()) event.preventDefault()
      }}
    >
      <a className="skip-link" href="#contenu">
        Aller au contenu
      </a>
      {signedOut ? (
        <header className="public-bar">
          <Brand />
        </header>
      ) : (
        <Sidebar
          path={path}
          account={account}
          rail={rail}
          counts={{ '/expenses': expenseCount, '/messagerie': unreadCount }}
        />
      )}
      <div id="contenu" className="shell-content" tabIndex={-1}>
        {account && <TopBar path={path} account={account} todo={todo} />}
        {children}
      </div>
      {aside}
      <Toast />
    </div>
  )
}

function Brand() {
  return (
    <a className="brand" href="/" aria-label="Jini, accueil">
      <img src="/taxipay-logo.png" alt="TaxiPay" width="68" height="40" />
      <span>Jini</span>
    </a>
  )
}

const NOBODY = { permissions: [], capacities: [], employed: false }

// Barre du haut : où l'on est, ce qui attend, et qui est connecté.
function TopBar({ path, account, todo }: { path: string; account: Account; todo: Todo | null }) {
  const entry =
    visibleEntries(account).find((e) => e.path === path) ?? MENU.find((e) => e.path === path)
  const group = GROUPS.find((g) => g.id === entry?.group)
  const page = entry?.label ?? (path === '/' ? 'Accueil' : 'Jini')
  // Plusieurs onglets ouverts : chacun porte le nom de sa page.
  useEffect(() => {
    document.title = page === 'Jini' ? page : `${page} · Jini`
  }, [page])
  return (
    <div className="topbar">
      <p className="crumbs">
        {group && group.label !== entry?.label && <span>{group.label}</span>}
        <strong>{page}</strong>
      </p>
      <Bell todo={todo} />
      <Me path={path} account={account} />
    </div>
  )
}

/** Ce qui attend la personne, sans quitter la page : on y valide une dépense comme sur l'accueil. */
function Bell({ todo }: { todo: Todo | null }) {
  const [open, setOpen] = useState(false)
  const count = todo?.tasks.length ?? 0
  return (
    <>
      <button
        type="button"
        className="bell"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
        data-testid="task-bell"
      >
        <Icon name="bell" />
        <Count value={count} />
        <span className="sr-only">
          {count > 1 ? 'choses à faire' : count === 1 ? 'chose à faire' : 'Rien à faire'}
        </span>
      </button>
      {open && todo && (
        <Dialog
          label="À faire pour moi"
          variant="panel"
          onClose={() => setOpen(false)}
          testId="bell-panel"
        >
          {/* Un lien suivi mène ailleurs : le volet se ferme. */}
          <div
            className="sheet-body"
            onClick={(event) => (event.target as Element).closest('a') && setOpen(false)}
          >
            <h2>À faire pour moi</h2>
            <Suspense fallback={null}>
              <TodoList todo={todo} />
            </Suspense>
          </div>
        </Dialog>
      )}
    </>
  )
}

/** Sa photo ou ses initiales : un clic ouvre le petit menu de son compte. */
function Me({ path, account }: { path: string; account: Account }) {
  const { leave, leaving, failed } = useLeave()
  const personal = visibleEntries(account).filter((e) => e.group === 'personal' && !e.aside)
  const order = ['/account', '/fiches-de-paie', '/guide']
  const name = [account.given_name, account.family_name].filter(Boolean).join(' ')
  const roles = roleOf(account)

  return (
    <Popover
      label={name ? `Menu ${of(name)}` : 'Menu de mon compte'}
      className="me nav-link"
      trigger={
        <>
          {account.given_name ? (
            <Avatar
              person={{
                user_id: account.user_id,
                given_name: account.given_name,
                family_name: account.family_name ?? '',
                photo: account.photo,
                functions: [],
              }}
              tint="solid"
            />
          ) : (
            <span className="portrait solid" aria-hidden="true">
              <Icon name="account" />
            </span>
          )}
          <span className="me-text">
            <strong>{account.given_name ?? 'Mon compte'}</strong>
            <small>{roles}</small>
          </span>
        </>
      }
      testId="me"
    >
      {() => (
        <div className="menu-list">
          <p className="menu-head">
            <strong>{name || 'Mon compte'}</strong>
            <small>{roles}</small>
          </p>
          {personal
            .toSorted((a, b) => order.indexOf(a.path) - order.indexOf(b.path))
            .map((entry) => (
              <a
                key={entry.path}
                href={entry.path}
                aria-current={entry.path === path ? 'page' : undefined}
                data-testid={`me-${entry.testId}`}
              >
                {entry.label}
              </a>
            ))}
          <hr />
          <button
            type="button"
            className="danger-text"
            disabled={leaving}
            onClick={() => void leave()}
            data-testid="me-sign-out"
          >
            Se déconnecter
          </button>
          {failed && <p role="alert">Déconnexion impossible pour l'instant. Réessayez.</p>}
        </div>
      )}
    </Popover>
  )
}

function Sidebar({
  path,
  account,
  counts,
  rail,
}: {
  path: string
  account: Account | undefined
  counts: Record<string, number>
  rail: boolean
}) {
  const entries = onePerPath(visibleEntries(account ?? NOBODY).filter((entry) => !entry.aside))
  const current = entries.find((entry) => entry.path === path)
  // Sans choix de la personne, la rubrique de la page en cours est ouverte.
  const [chosenGroup, setChosenGroup] = useState<string | null>()
  const openGroup = chosenGroup === undefined ? current?.group : chosenGroup
  const [seen, setSeen] = useState(path)
  if (seen !== path) {
    setSeen(path)
    setChosenGroup(undefined)
  }
  const [menuOpen, setMenuOpen] = useState(false)

  useEffect(() => {
    if (!menuOpen) return
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuOpen(false)
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [menuOpen])

  const [query, setQuery] = useState('')
  const found = find(query, account ?? NOBODY)

  const personal = entries.filter((entry) => entry.group === 'personal')
  const shortcuts = SHORTCUTS.filter((s) => entries.some((entry) => entry.path === s.path)).slice(
    0,
    3,
  )

  return (
    <header
      className="sidebar"
      data-open={menuOpen}
      onClick={(event) => {
        // Au téléphone, le menu se referme sur la page choisie.
        if ((event.target as Element).closest('a')) setMenuOpen(false)
      }}
    >
      <Brand />
      <nav id="navigation" aria-label="Navigation">
        {account && (
          <SearchBox
            label="Chercher une page"
            value={query}
            onChange={setQuery}
            onSubmit={() => found[0] && go(found[0].href)}
            testId="menu-search"
          />
        )}
        {query.trim() !== '' && (
          <ul className="search-results" data-testid="menu-search-results">
            {found.length === 0 && <li className="search-none">Rien à ce nom.</li>}
            {found.map((item) => (
              <li key={item.href}>
                <a
                  className="nav-link"
                  href={item.href}
                  onClick={() => {
                    setQuery('')
                    setMenuOpen(false)
                  }}
                >
                  <span>
                    {item.label}
                    <small>{item.context}</small>
                  </span>
                </a>
              </li>
            ))}
          </ul>
        )}
        <div className="nav-pages" hidden={query.trim() !== ''}>
          <div className="nav-scroll">
            {PARTS.map((part) => {
              const groups = GROUPS.filter(
                (group) => group.part === part.id && entries.some((e) => e.group === group.id),
              )
              if (groups.length === 0 && part.id !== 'daily') return null
              return (
                <section key={part.id} aria-labelledby={`part-${part.id}`}>
                  <h2 id={`part-${part.id}`}>{part.label}</h2>
                  {part.id === 'daily' && (
                    <a
                      className="nav-link"
                      href="/"
                      aria-current={path === '/' ? 'page' : undefined}
                    >
                      <Subject name="home" solid={path === '/'} />
                      Accueil
                    </a>
                  )}
                  {groups.map((group) => {
                    const items = entries.filter((entry) => entry.group === group.id)
                    const [only] = items
                    if (!only) return null
                    if (items.length === 1)
                      return (
                        <NavItem key={group.id} entry={only} path={path}>
                          <Subject name={group.id} solid={only.path === path} />
                          {only.label}
                          <Count value={counts[only.path] ?? 0} />
                        </NavItem>
                      )
                    const open = openGroup === group.id
                    return (
                      <div key={group.id} className="nav-group">
                        <button
                          type="button"
                          className="nav-link"
                          aria-expanded={open}
                          aria-controls={`nav-${group.id}`}
                          onClick={() => setChosenGroup(open ? null : group.id)}
                        >
                          <Subject name={group.id} />
                          {group.label}
                          <Icon name="chevron" />
                        </button>
                        <ul id={`nav-${group.id}`} hidden={!open}>
                          {items.map((entry) => (
                            <li key={entry.path}>
                              <NavItem entry={entry} path={path} />
                            </li>
                          ))}
                        </ul>
                      </div>
                    )
                  })}
                </section>
              )
            })}
            {account === undefined && (
              <div className="nav-wait" role="status" aria-label="Chargement du menu">
                {Array.from({ length: 7 }, (_, i) => (
                  <span key={i} />
                ))}
              </div>
            )}
          </div>
          <section className="nav-personal" aria-labelledby="part-me">
            <h2 id="part-me">Moi</h2>
            <div>
              {personal.map((entry) => (
                <NavItem key={entry.path} entry={entry} path={path}>
                  <Subject
                    name={PERSONAL_ICONS[entry.path] ?? 'account'}
                    solid={entry.path === path}
                  />
                  {entry.path === '/fiches-de-paie' ? 'Fiches de paie' : entry.label}
                </NavItem>
              ))}
            </div>
          </section>
        </div>
      </nav>
      {rail && <Rail path={path} entries={entries} counts={counts} />}
      {/* Téléphone : les pages de tous les jours sous le pouce, le reste derrière « Menu ». */}
      <div className="bottom-bar">
        <a href="/" aria-current={path === '/' ? 'page' : undefined}>
          <Icon name="home" />
          Accueil
        </a>
        {shortcuts.map((shortcut) => (
          <a
            key={shortcut.path}
            href={shortcut.path}
            aria-current={shortcut.path === path ? 'page' : undefined}
          >
            <Icon name={shortcut.icon} />
            <Count value={counts[shortcut.path] ?? 0} />
            {shortcut.label}
          </a>
        ))}
        <button
          type="button"
          aria-expanded={menuOpen}
          aria-controls="navigation"
          onClick={() => setMenuOpen(!menuOpen)}
          data-testid="menu-toggle"
        >
          <Icon name="menu" />
          {menuOpen ? 'Fermer' : 'Menu'}
        </button>
      </div>
    </header>
  )
}

// Messagerie en plein écran, sur ordinateur : une icône par rubrique, vers sa première page.
function Rail({
  path,
  entries,
  counts,
}: {
  path: string
  entries: MenuEntry[]
  counts: Record<string, number>
}) {
  const { leave, leaving, failed } = useLeave()
  const link = (href: string, icon: IconName, label: string) => (
    <a
      key={href}
      href={href}
      aria-current={href === path ? 'page' : undefined}
      data-testid={`rail-${icon}`}
    >
      <Subject name={icon} solid={href === path} />
      <Count value={counts[href] ?? 0} />
      {label}
    </a>
  )
  return (
    <nav className="rail" aria-label="Rubriques">
      {PARTS.map((part) => (
        <div key={part.id} role="group" aria-label={part.label}>
          {part.id === 'daily' && link('/', 'home', 'Accueil')}
          {GROUPS.filter((group) => group.part === part.id).map((group) => {
            const first = entries.find((entry) => entry.group === group.id)
            return first && link(first.path, group.id, group.label)
          })}
        </div>
      ))}
      <div className="rail-end">
        {link('/account', 'account', 'Mon compte')}
        <button
          type="button"
          disabled={leaving}
          onClick={() => void leave()}
          data-testid="rail-leave"
        >
          <Subject name="leave" hue="account" />
          {failed ? 'Réessayer' : 'Se déconnecter'}
        </button>
      </div>
    </nav>
  )
}

const PERSONAL_ICONS: Record<string, IconName> = {
  '/fiches-de-paie': 'payslips',
  '/files': 'files',
  '/guide': 'guide',
}

// Les trois premières permises : le reste est dans « Menu ».
const SHORTCUTS = [
  { path: '/messagerie', label: 'Messages', icon: 'messages' },
  { path: '/capital', label: 'Capital', icon: 'capital' },
  { path: '/expenses', label: 'Dépenses', icon: 'expenses' },
  { path: '/signatures', label: 'Signatures', icon: 'signatures' },
] as const

function NavItem({
  entry,
  path,
  children,
}: {
  entry: MenuEntry
  path: string
  children?: ReactNode
}) {
  const current = entry.path === path
  const link = useRef<HTMLAnchorElement>(null)
  // Petit écran : la page ouverte se voit dans le menu, même en bas d'une longue rubrique.
  useEffect(() => {
    const menu = link.current?.closest('.nav-scroll')
    if (!current || !link.current || !menu) return
    const hidden = link.current.getBoundingClientRect().bottom - menu.getBoundingClientRect().bottom
    if (hidden > 0) menu.scrollTop += hidden + 12
  }, [current])
  return (
    <a
      ref={link}
      className="nav-link"
      href={entry.path}
      data-testid={`nav-${entry.testId}`}
      aria-current={current ? 'page' : undefined}
    >
      {children ?? entry.label}
    </a>
  )
}

function Count({ value }: { value: number }) {
  return value > 0 ? <span className="count">{value}</span> : null
}

function onePerPath(entries: MenuEntry[]): MenuEntry[] {
  return entries.filter((entry, i) => entries.findIndex((e) => e.path === entry.path) === i)
}

function roleOf(account: Account): string | null {
  const roles = [...account.functions.map(functionLabel), ...account.capacities.map(capacityLabel)]
  return roles.length > 0 ? roles.join(', ') : null
}

function useLeave() {
  const [leaving, setLeaving] = useState(false)
  const [failed, setFailed] = useState(false)
  async function leave() {
    setLeaving(true)
    try {
      window.location.assign(await signOut())
    } catch {
      setLeaving(false)
      setFailed(true)
    }
  }
  return { leave, leaving, failed }
}
