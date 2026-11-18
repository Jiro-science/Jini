import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import { fetchAccount, fetchTodo, signOut, type Account } from '../api'
import { GROUPS, quickActions, visibleEntries, type MenuEntry } from '../menu'
import Icon from './Icon'

// Cadre de l'application (porteur, 18/11/2026 : « comme sur Cloudflare, une barre sur le côté et
// des propositions en haut », identité du site TaxiPay) :
// - barre latérale groupée par domaine, repliable sur téléphone ;
// - barre du haut : recherche (Ctrl + K), « + Créer », tâches, visite guidée, compte.
// Les entrées suivent les permissions ; le serveur reste seul juge.

import { OPEN_TOUR } from '../events'

const FUNCTION_LABELS: Record<string, string> = {
  president: 'Président',
  general_manager: 'Direction générale',
  finance: 'Finance',
  department_head: 'Chef de pôle',
  employee: 'Salarié',
  tech_admin: 'Administrateur technique',
  hr: 'Ressources humaines',
  founder: 'Fondateur',
  external_shareholder: 'Associé',
}

function roleLabel(account: Account): string {
  const roles = [...account.functions, ...account.capacities]
  return roles.map((r) => FUNCTION_LABELS[r] ?? r).join(' · ') || 'Compte Jini'
}

function initials(account: Account): string {
  const a = account.given_name?.[0] ?? ''
  const b = account.family_name?.[0] ?? ''
  return (a + b).toUpperCase() || 'J'
}

export default function Shell({ path, children }: { path: string; children: ReactNode }) {
  const [account, setAccount] = useState<Account | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [tasks, setTasks] = useState(0)
  const [drawer, setDrawer] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    fetchAccount(controller.signal)
      .then(setAccount)
      .catch(() => undefined)
      .finally(() => setLoaded(true))
    fetchTodo(controller.signal)
      .then((todo) => setTasks(todo.tasks.length))
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  // Hors session (connexion, lien de signature, vérification) : la page seule, avec la marque.
  if (!account) {
    return (
      <div className="public-frame">
        {loaded && (
          <header className="public-bar">
            <Brand />
          </header>
        )}
        {children}
      </div>
    )
  }
  const entries = visibleEntries(account.permissions)
  const current = entries.find((e) => e.path === path)
  return (
    <div className={`shell${drawer ? ' drawer-open' : ''}`}>
      <Sidebar entries={entries} path={path} onNavigate={() => setDrawer(false)} />
      {drawer && (
        <button
          type="button"
          className="drawer-backdrop"
          aria-label="Fermer le menu"
          onClick={() => setDrawer(false)}
        />
      )}
      <div className="shell-main">
        <AppBar
          account={account}
          entries={entries}
          tasks={tasks}
          title={path === '/' ? 'Accueil' : (current?.label ?? '')}
          onMenu={() => setDrawer(true)}
        />
        <div className="shell-content">{children}</div>
      </div>
    </div>
  )
}

function Brand() {
  return (
    <a className="brand" href="/" aria-label="Jini, accueil">
      <img src="/taxipay-logo.png" alt="TaxiPay" width="55" height="32" />
      <span>Jini</span>
    </a>
  )
}

function Sidebar({
  entries,
  path,
  onNavigate,
}: {
  entries: MenuEntry[]
  path: string
  onNavigate: () => void
}) {
  return (
    <aside className="sidebar" aria-label="Menu principal">
      <div className="sidebar-head">
        <Brand />
      </div>
      <nav className="sidebar-nav">
        <a
          href="/"
          className="side-link"
          aria-current={path === '/' ? 'page' : undefined}
          data-testid="nav-home"
          onClick={onNavigate}
        >
          <Icon name="home" />
          <span>Accueil</span>
        </a>
        {GROUPS.map((group) => {
          const items = entries.filter((e) => e.group === group)
          if (items.length === 0) return null
          return (
            <div key={group} className="side-group">
              <p className="side-group-title">{group}</p>
              {items.map((entry) => (
                <a
                  key={entry.path}
                  href={entry.path}
                  className="side-link"
                  data-testid={`nav-${entry.testId}`}
                  aria-current={entry.path === path ? 'page' : undefined}
                  onClick={onNavigate}
                >
                  <Icon name={entry.icon} />
                  <span>{entry.label}</span>
                </a>
              ))}
            </div>
          )
        })}
      </nav>
      <p className="sidebar-foot">TaxiPay SAS · Libreville</p>
    </aside>
  )
}

function AppBar({
  account,
  entries,
  tasks,
  title,
  onMenu,
}: {
  account: Account
  entries: MenuEntry[]
  tasks: number
  title: string
  onMenu: () => void
}) {
  const actions = quickActions(account.permissions)
  return (
    <header className="appbar">
      <button type="button" className="icon-button only-mobile" aria-label="Menu" onClick={onMenu}>
        <Icon name="menu" />
      </button>
      <p className="appbar-title">{title}</p>
      <Search entries={entries} />
      <div className="appbar-actions">
        {actions.length > 0 && <CreateMenu actions={actions} />}
        <button
          type="button"
          className="icon-button"
          title="Visite guidée"
          aria-label="Visite guidée"
          data-testid="open-tour"
          onClick={() => window.dispatchEvent(new Event(OPEN_TOUR))}
        >
          <Icon name="compass" />
        </button>
        <a className="icon-button bell" href="/" title="À faire" aria-label={`À faire : ${tasks}`}>
          <Icon name="bell" />
          {tasks > 0 && <span className="bell-count">{tasks > 9 ? '9+' : tasks}</span>}
        </a>
        <UserMenu account={account} />
      </div>
    </header>
  )
}

function useOutside(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) close()
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close()
    }
    document.addEventListener('mousedown', onClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [open, close])
  return ref
}

function Search({ entries }: { entries: MenuEntry[] }) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const ref = useOutside(open, () => setOpen(false))
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        input.current?.focus()
        setOpen(true)
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])
  const found = useMemo(() => {
    const q = query
      .normalize('NFD')
      .replace(/\p{Diacritic}/gu, '')
      .toLowerCase()
      .trim()
    const plain = (s: string) =>
      s
        .normalize('NFD')
        .replace(/\p{Diacritic}/gu, '')
        .toLowerCase()
    return entries.filter((e) => !q || plain(e.label).includes(q) || plain(e.group).includes(q))
  }, [entries, query])
  return (
    <div className="search" ref={ref}>
      <Icon name="search" size={18} />
      <input
        ref={input}
        type="search"
        placeholder="Rechercher une page…"
        aria-label="Rechercher une page"
        value={query}
        data-testid="search"
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQuery(e.target.value)
          setOpen(true)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && found[0]) window.location.assign(found[0].path)
        }}
      />
      <kbd className="only-desktop">Ctrl K</kbd>
      {open && found.length > 0 && (
        <div className="popover search-results" role="listbox">
          {found.slice(0, 8).map((e) => (
            <a
              key={e.path}
              href={e.path}
              className="popover-item"
              role="option"
              aria-selected="false"
            >
              <Icon name={e.icon} size={18} />
              <span>{e.label}</span>
              <small>{e.group}</small>
            </a>
          ))}
        </div>
      )}
    </div>
  )
}

function CreateMenu({ actions }: { actions: ReturnType<typeof quickActions> }) {
  const [open, setOpen] = useState(false)
  const ref = useOutside(open, () => setOpen(false))
  return (
    <div className="dropdown" ref={ref}>
      <button
        type="button"
        className="button create-button"
        aria-expanded={open}
        data-testid="create-menu"
        onClick={() => setOpen(!open)}
      >
        <Icon name="plus" size={18} />
        <span className="only-desktop">Créer</span>
      </button>
      {open && (
        <div className="popover align-right" role="menu">
          {actions.map((a) => (
            <a key={a.label} href={a.path} className="popover-item" role="menuitem">
              <Icon name={a.icon} size={18} />
              <span>{a.label}</span>
            </a>
          ))}
        </div>
      )}
    </div>
  )
}

function UserMenu({ account }: { account: Account }) {
  const [open, setOpen] = useState(false)
  const ref = useOutside(open, () => setOpen(false))
  const name = [account.given_name, account.family_name].filter(Boolean).join(' ')
  return (
    <div className="dropdown" ref={ref}>
      <button
        type="button"
        className="avatar-button"
        aria-expanded={open}
        aria-label="Mon compte"
        data-testid="user-menu"
        onClick={() => setOpen(!open)}
      >
        <span className="avatar">{initials(account)}</span>
      </button>
      {open && (
        <div className="popover align-right user-popover" role="menu">
          <div className="user-card">
            <span className="avatar large">{initials(account)}</span>
            <div>
              <strong>{name || 'Mon compte'}</strong>
              <small>{roleLabel(account)}</small>
            </div>
          </div>
          <a href="/account" className="popover-item" role="menuitem">
            <Icon name="user" size={18} />
            <span>Mon compte</span>
          </a>
          <a href="/guide" className="popover-item" role="menuitem">
            <Icon name="book" size={18} />
            <span>Mode d’emploi</span>
          </a>
          <button
            type="button"
            className="popover-item"
            role="menuitem"
            onClick={() => {
              void signOut()
                .then((url) => window.location.assign(url))
                .catch(() => window.location.assign('/sign-in'))
            }}
          >
            <Icon name="logout" size={18} />
            <span>Se déconnecter</span>
          </button>
        </div>
      )}
    </div>
  )
}
