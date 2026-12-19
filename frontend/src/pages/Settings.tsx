import { useEffect, useState, useSyncExternalStore, type FormEvent } from 'react'

import {
  ApiError,
  changeSetting,
  fetchAccount,
  fetchSettings,
  NotSignedInError,
  type SettingItem,
  type SettingsView,
} from '../api'
import { SETTING_GROUPS, settingHelp, settingLabel, settingValue } from '../labels'
import Dialog from '../components/Dialog'
import Circuits from '../components/Circuits'
import { Row } from '../components/Records'
import Help from '../components/Help'
import Icon, { type IconName } from '../components/Icon'
import SearchBox from '../components/SearchBox'
import { matches } from '../search'
import PageHeader from '../components/PageHeader'

// Réglages courants (SPEC §7.2, RG-18) : ce qui n'est pas encore décidé reste réglable. Le
// Président change une valeur avec un pourquoi ; chaque changement est audité et ancré, et
// s'applique aussitôt. Sans valeur saisie ici, la valeur de la configuration s'applique.

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'setting_value_invalid') return 'Valeur hors des bornes permises.'
    if (error.code === 'setting_inconsistent')
      return 'Incohérent avec un autre réglage (un rappel doit précéder la remontée).'
    if (error.status === 403) return 'Seul le Président change un réglage (connexion récente).'
    if (error.status === 422) return 'Indiquez une valeur et un pourquoi.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

async function fetchView(
  signal?: AbortSignal,
): Promise<{ view: SettingsView; canManage: boolean; permissions: string[] }> {
  const [view, account] = await Promise.all([
    fetchSettings(signal),
    fetchAccount(signal).catch(() => null),
  ])
  const permissions = account?.permissions ?? []
  return { view, canManage: permissions.includes('settings.manage'), permissions }
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: SettingsView; canManage: boolean; permissions: string[] }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function SettingsPage() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [category = '', target] = useHash().split('/')
  const [query, setQuery] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    fetchView(controller.signal)
      .then((ready) => setState({ type: 'ready', ...ready }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function save(body: Record<string, unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await changeSetting(body)
      setState({ type: 'ready', ...(await fetchView()) })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  const all = state.type === 'ready' ? grouped(state.view.settings) : []
  // Sur ordinateur, la première catégorie est ouverte d'office.
  const shown = category || (all[0]?.id ?? 'validation')
  const groups = query.trim()
    ? all
        .map((group) => ({
          ...group,
          settings: group.settings.filter((s) =>
            matches(query, `${settingLabel(s.key)} ${settingHelp(s.key)} ${group.title}`),
          ),
        }))
        .filter((group) => group.settings.length > 0)
    : all.filter((group) => group.id === shown)

  return (
    <main className="page">
      <PageHeader
        title="Réglages"
        help={<Help section="reglages" />}
        lead="Seuils, délais et circuits que vous pouvez changer."
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Les réglages ne vous sont pas ouverts.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="setting-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <div className="settings" data-open={category !== '' || query.trim() !== ''}>
            <aside>
              <SearchBox
                label="Chercher un réglage"
                value={query}
                onChange={setQuery}
                testId="settings-search"
              />
              <Categories
                view={state.view}
                permissions={state.permissions}
                current={shown}
                onChoose={() => setQuery('')}
              />
            </aside>
            <div>
              <p className="settings-back">
                <a href="#" data-testid="settings-back" onClick={() => setQuery('')}>
                  ← Toutes les catégories
                </a>
              </p>
              {groups.map((group) => (
                <section key={group.id} className="panel" data-testid="settings">
                  <h2>{group.title}</h2>
                  <ul className="records">
                    {group.settings.map((setting) => (
                      <Setting
                        key={`${setting.key}-${setting.key === target}`}
                        setting={setting}
                        canManage={state.canManage}
                        initiallyOpen={setting.key === target}
                        failure={failure}
                        save={save}
                      />
                    ))}
                  </ul>
                </section>
              ))}
              {query.trim() !== '' && groups.length === 0 && (
                <section className="panel">
                  <p>Aucun réglage à ce nom.</p>
                </section>
              )}
              {query.trim() === '' && shown === 'validation' && (
                <Circuits canManage={state.canManage} />
              )}
              {query.trim() === '' && shown === 'historique' && <History view={state.view} />}
            </div>
          </div>
        </>
      )}
    </main>
  )
}

// La catégorie ouverte est dans l'adresse : le bouton « retour » du navigateur ramène à la liste.
function useHash(): string {
  return useSyncExternalStore(
    (notify) => {
      window.addEventListener('hashchange', notify)
      return () => window.removeEventListener('hashchange', notify)
    },
    () => window.location.hash.slice(1),
  )
}

type Group = { id: string; title: string; settings: SettingItem[] }

// Un réglage ajouté côté serveur sans libellé ici reste visible, sous « Autres ».
function grouped(settings: SettingItem[]): Group[] {
  const groups = SETTING_GROUPS.map((group) => ({
    ...group,
    settings: Object.keys(group.settings).flatMap((key) => settings.filter((s) => s.key === key)),
  }))
  const other = settings.filter((s) => settingHelp(s.key) === undefined)
  return [...groups, { id: 'autres', title: 'Autres', settings: other }].filter(
    (g) => g.settings.length > 0,
  )
}

// Ce qui se règle ailleurs, avec ses propres règles de validation.
const ELSEWHERE: {
  href: string
  permission: string
  title: string
  icon: IconName
}[] = [
  {
    href: '/statuts',
    permission: 'capital.read',
    title: 'Paramètres statutaires',
    icon: 'capital',
  },
  {
    href: '/decisions',
    permission: 'decisions.read',
    title: 'Fonctions et droits',
    icon: 'directory',
  },
  {
    href: '/departments',
    permission: 'departments.manage',
    title: 'Pôles',
    icon: 'company',
  },
]

const ICONS: Record<string, IconName> = {
  depenses: 'expenses',
  finances: 'finances',
  signature: 'signatures',
  documents: 'documents',
  signalements: 'alert',
}

function Categories({
  view,
  permissions,
  current,
  onChoose,
}: {
  view: SettingsView
  permissions: string[]
  current: string
  onChoose: () => void
}) {
  const items: { href: string; title: string; icon: IconName }[] = [
    ...grouped(view.settings).map((g) => ({
      href: `#${g.id}`,
      title: g.title,
      icon: ICONS[g.id] ?? 'settings',
    })),
    { href: '#validation', title: 'Qui valide quoi', icon: 'check' },
    ...ELSEWHERE.filter((l) => permissions.includes(l.permission)),
    ...(view.history.length > 0
      ? [{ href: '#historique', title: 'Historique', icon: 'clock' } as const]
      : []),
  ]
  return (
    <nav aria-label="Catégories de réglages">
      {items.map((item) => (
        <a
          key={item.href}
          className="category"
          href={item.href}
          aria-current={item.href === `#${current}` ? 'true' : undefined}
          onClick={onChoose}
        >
          <Icon name={item.icon} />
          {item.title}
          <Icon name="chevron" />
        </a>
      ))}
    </nav>
  )
}

function History({ view }: { view: SettingsView }) {
  return (
    <section className="panel">
      <h2>Historique</h2>
      <ul className="history">
        {view.history.map((change, index) => (
          <li key={`${change.changed_at}-${index}`}>
            <strong>
              {settingLabel(change.key)} : {change.value}
            </strong>
            <small>
              {change.changed_by}, {DATE.format(new Date(change.changed_at))}. {change.rationale}
            </small>
          </li>
        ))}
      </ul>
    </section>
  )
}

const UNITS: Record<string, string> = {
  xaf: ' (XAF)',
  days: ' (jours)',
  months: ' (mois)',
  minutes: ' (minutes)',
  megabytes: ' (Mo)',
}

function Setting({
  setting,
  canManage,
  initiallyOpen,
  failure,
  save,
}: {
  setting: SettingItem
  canManage: boolean
  initiallyOpen: boolean
  failure: string | null
  save: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [open, setOpen] = useState(initiallyOpen && canManage)
  const [value, setValue] = useState(setting.value ?? '')
  const [rationale, setRationale] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (await save({ key: setting.key, value, rationale })) {
      setOpen(false)
      setRationale('')
    }
  }

  return (
    <li data-testid="setting" data-key={setting.key}>
      <Row editable={canManage} onOpen={() => setOpen(true)} testId="setting-edit">
        <span className="record-main">
          <strong>{settingLabel(setting.key)}</strong>
          <span>{settingHelp(setting.key)}</span>
        </span>
        <span className="setting-value">
          <strong data-testid="setting-value">{settingValue(setting.kind, setting.value)}</strong>
          {setting.source !== 'jini' && <small>valeur de départ</small>}
        </span>
      </Row>
      {open && (
        <Dialog label={settingLabel(setting.key)} onClose={() => setOpen(false)}>
          {failure && (
            <p role="alert" className="notice">
              {failure}
            </p>
          )}
          <form className="form" onSubmit={submit} data-testid="setting-form">
            <h2>{settingLabel(setting.key)}</h2>
            <p>{settingHelp(setting.key)}</p>
            <label>
              Nouvelle valeur{UNITS[setting.kind]}
              {setting.kind === 'choice' ? (
                <select name="value" value={value} onChange={(e) => setValue(e.target.value)}>
                  {(setting.choices ?? []).map((choice) => (
                    <option key={choice} value={choice}>
                      {settingValue('choice', choice)}
                    </option>
                  ))}
                </select>
              ) : setting.kind === 'yes_no' ? (
                <select name="value" value={value} onChange={(e) => setValue(e.target.value)}>
                  <option value="1">Oui</option>
                  <option value="0">Non</option>
                </select>
              ) : setting.kind === 'text' ? (
                <input
                  name="value"
                  value={value}
                  minLength={setting.minimum}
                  maxLength={setting.maximum}
                  onChange={(e) => setValue(e.target.value)}
                  required
                />
              ) : setting.kind === 'email' ? (
                <input
                  name="value"
                  type="email"
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                  required
                />
              ) : (
                <input
                  name="value"
                  inputMode="numeric"
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                  required
                />
              )}
            </label>
            <label>
              Pourquoi
              <input
                name="rationale"
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
                required
                minLength={3}
              />
            </label>
            <div className="actions">
              <button type="submit" className="button" data-testid="setting-submit">
                Enregistrer
              </button>
            </div>
          </form>
        </Dialog>
      )}
    </li>
  )
}
