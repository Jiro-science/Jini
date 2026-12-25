import {
  useEffect,
  useState,
  useSyncExternalStore,
  type CSSProperties,
  type FormEvent,
} from 'react'

import {
  ApiError,
  changeSetting,
  fetchAccount,
  fetchSettings,
  NotSignedInError,
  type SettingItem,
  type SettingsView,
} from '../api'
import { SETTING_GROUPS, settingHelp, settingLabel, settingOutcome, settingValue } from '../labels'
import { groupDigits } from '../format'
import { AmountField, Choice, FormFoot, Why } from '../components/Fields'
import Circuits from '../components/Circuits'
import { Row } from '../components/Records'
import Help from '../components/Help'
import Icon, { type IconName } from '../components/Icon'
import SearchBox from '../components/SearchBox'
import { matches } from '../search'
import PageHeader from '../components/PageHeader'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Réglages courants (SPEC §7.2, RG-18) : ce qui n'est pas encore décidé reste réglable. Le
// Président change une valeur avec un pourquoi ; chaque changement est audité et ancré, et
// s'applique aussitôt. Sans valeur saisie ici, la valeur de la configuration s'applique.

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })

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

type Loaded = {
  view: SettingsView
  canManage: boolean
  /** L'administrateur technique ne voit et ne change que les réglages techniques (ADR-0062). */
  technical: boolean
  permissions: string[]
}

async function fetchView(signal?: AbortSignal): Promise<Loaded> {
  const permissions = (await fetchAccount(signal).catch(() => null))?.permissions ?? []
  const technical =
    permissions.includes('settings.technical') && !permissions.includes('settings.read')
  const view = await fetchSettings(signal, technical)
  return {
    view,
    technical,
    canManage: technical || permissions.includes('settings.manage'),
    permissions,
  }
}

type State =
  | { type: 'loading' }
  | ({ type: 'ready' } & Loaded)
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function SettingsPage() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [openKey, setOpenKey] = useState<string | null>(null)
  const [wanted = '', target] = useHash().split('/')
  const [query, setQuery] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchView(controller.signal),
      (ready) => setState({ type: 'ready', ...ready }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
      else setState({ type: 'error' })
    })
    return () => controller.abort()
  }, [])

  function open(key: string | null) {
    setFailure(null)
    setOpenKey(key)
  }

  async function save(body: Record<string, unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await changeSetting(body, state.type === 'ready' && state.technical)
      setState({ type: 'ready', ...(await fetchView()) })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  const all = state.type === 'ready' ? grouped(state.view.settings) : []
  const technical = state.type === 'ready' && state.technical
  // Un ancien lien vers un sujet disparu ramène à la liste.
  const category = ['validation', 'historique', ...all.map((group) => group.id)].includes(wanted)
    ? wanted
    : ''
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
    : all.filter((group) => technical || group.id === shown)

  return (
    <main className="page">
      <PageHeader
        title="Réglages"
        help={<Help section={technical ? 'reglages-techniques' : 'reglages'} />}
        lead={
          technical
            ? 'Les réglages techniques de Jini. Les autres sont au Président.'
            : 'Les règles du quotidien de Jini, rangées par sujet.'
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Les réglages ne vous sont pas ouverts.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && (
        <>
          <div
            className={technical ? undefined : 'settings'}
            data-open={category !== '' || query.trim() !== ''}
          >
            <aside hidden={technical}>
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
              <p className="settings-back" hidden={technical}>
                <a href="#" data-testid="settings-back" onClick={() => setQuery('')}>
                  ← Toutes les catégories
                </a>
              </p>
              {groups.map((group) => (
                <section key={group.id} className="settings-group" data-testid="settings">
                  <Subject group={group} />
                  {partsOf(group).map((part) => (
                    <section key={part.title}>
                      <h3>{part.title}</h3>
                      <ul className="settings-rows">
                        {part.settings.map((setting) => (
                          <Setting
                            key={setting.key}
                            setting={setting}
                            canManage={state.canManage}
                            open={(openKey ?? target) === setting.key}
                            onOpen={() => open(setting.key)}
                            onClose={() => open('')}
                            failure={failure}
                            save={save}
                          />
                        ))}
                      </ul>
                    </section>
                  ))}
                </section>
              ))}
              {groups.length > 0 && (
                <p className="discreet">
                  Chaque changement est noté dans l'historique, avec qui l'a fait et quand.
                  {technical && ' Le Président et les fondateurs sont prévenus.'}
                </p>
              )}
              {query.trim() !== '' && groups.length === 0 && (
                <section className="panel">
                  <p>Aucun réglage à ce nom.</p>
                </section>
              )}
              {!technical && query.trim() === '' && shown === 'validation' && (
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

/** Les petits groupes d'un sujet ; une clé non rangée s'affiche à la fin. */
function partsOf(group: Group): { title: string; settings: SettingItem[] }[] {
  const parts = SETTING_GROUPS.find((g) => g.id === group.id)?.parts ?? []
  const known = parts.flatMap((p) => p.keys)
  return [
    ...parts.map((p) => ({
      title: p.title,
      settings: p.keys.flatMap((key) => group.settings.filter((s) => s.key === key)),
    })),
    { title: 'Autres', settings: group.settings.filter((s) => !known.includes(s.key)) },
  ].filter((p) => p.settings.length > 0)
}

const changed = (s: SettingItem) => s.source === 'jini' && s.value !== s.origin

function Subject({ group }: { group: Group }) {
  const total = group.settings.length
  const count = group.settings.filter(changed).length
  const look = LOOKS[group.id]
  return (
    <header className="settings-subject">
      <span className="subject-tile" style={{ '--teinte': look?.hue } as CSSProperties}>
        <Icon name={look?.icon ?? 'settings'} />
      </span>
      <div>
        <h2>{group.title}</h2>
        <p>
          {total} réglage{total > 1 ? 's' : ''},{' '}
          {count === 0
            ? `${total > 1 ? 'tous ' : ''}à ${total > 1 ? 'leur' : 'sa'} valeur d'origine`
            : `${count} modifié${count > 1 ? 's' : ''}`}
        </p>
      </div>
    </header>
  )
}

// La même couleur sert au même sujet partout : menu, messagerie, réglages.
const LOOKS: Record<string, { icon: IconName; hue: string }> = {
  depenses: { icon: 'expenses', hue: 'var(--hue-expenses)' },
  finances: { icon: 'calendar', hue: 'var(--hue-finances)' },
  signature: { icon: 'signatures', hue: 'var(--hue-signatures)' },
  documents: { icon: 'documents', hue: 'var(--hue-documents)' },
  entreprise: { icon: 'company', hue: 'var(--hue-company)' },
  signalements: { icon: 'alert', hue: 'var(--hue-alert)' },
  autres: { icon: 'settings', hue: 'var(--hue-settings)' },
}

type Entry = {
  id: string
  title: string
  icon: IconName
  hue: string
  /** Une autre page, avec ses propres règles de validation. */
  href?: string
  permission?: string
}
// Ce qui sert au quotidien d'abord ; le reste sous « Avancé », replié (ADR-0062).
const DAILY: Entry[] = [
  entry('depenses'),
  entry('entreprise'),
  entry('documents'),
  {
    id: 'departments',
    title: 'Pôles',
    icon: 'directory',
    hue: 'var(--hue-directory)',
    href: '/departments',
    permission: 'departments.manage',
  },
]
const ADVANCED: Entry[] = [
  { id: 'validation', title: 'Qui valide quoi', icon: 'check', hue: 'var(--hue-expenses)' },
  {
    id: 'decisions',
    title: 'Fonctions et droits',
    icon: 'key',
    hue: 'var(--hue-directory)',
    href: '/decisions',
    permission: 'decisions.read',
  },
  {
    id: 'statutes',
    title: 'Paramètres statutaires',
    icon: 'shield',
    hue: 'var(--hue-capital)',
    href: '/statuts',
    permission: 'capital.read',
  },
  entry('finances'),
  entry('signature'),
  entry('signalements'),
  entry('autres'),
  {
    id: 'historique',
    title: 'Historique des changements',
    icon: 'clock',
    hue: 'var(--hue-guide)',
  },
]

function entry(id: string): Entry {
  const title = SETTING_GROUPS.find((g) => g.id === id)?.title ?? 'Autres'
  return { id, title, ...(LOOKS[id] ?? { icon: 'settings', hue: 'var(--hue-settings)' }) }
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
  const present = grouped(view.settings).map((g) => g.id)
  const visible = (e: Entry) => {
    if (e.permission) return permissions.includes(e.permission)
    if (e.id === 'historique') return view.history.length > 0
    return e.id === 'validation' || present.includes(e.id)
  }
  const line = (e: Entry) => (
    <a
      key={e.id}
      className="category"
      href={e.href ?? `#${e.id}`}
      aria-current={!e.href && e.id === current ? 'true' : undefined}
      onClick={onChoose}
    >
      <span className="subject-tile" style={{ '--teinte': e.hue } as CSSProperties}>
        <Icon name={e.icon} />
      </span>
      {e.title}
      <Icon name={e.href ? 'outside' : 'chevron'} />
    </a>
  )
  const inside = ADVANCED.some((e) => e.id === current)
  return (
    <nav aria-label="Catégories de réglages">
      <section>
        <h2>Au quotidien</h2>
        {DAILY.filter(visible).map(line)}
      </section>
      {/* Déjà dans une de ses catégories : ouvert, sinon l'endroit où l'on est resterait caché. */}
      <details
        key={String(inside)}
        open={inside}
        className="settings-advanced"
        data-testid="settings-advanced"
      >
        <summary>
          <strong>Avancé</strong>
          <small>
            Ce qui change rarement : circuits de validation, droits, délais, signature, données.
          </small>
        </summary>
        {ADVANCED.filter(visible).map(line)}
      </details>
    </nav>
  )
}

function History({ view }: { view: SettingsView }) {
  return (
    <section className="panel">
      <h2>Historique des changements</h2>
      <ul className="history">
        {view.history.map((change, index) => (
          <li key={`${change.changed_at}-${index}`}>
            <strong>
              {settingLabel(change.key)} :{' '}
              {settingValue(
                view.settings.find((s) => s.key === change.key)?.kind ?? 'text',
                change.value,
              )}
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

const UNITS: Record<string, string | undefined> = {
  days: 'jours',
  months: 'mois',
  minutes: 'minutes',
  megabytes: 'Mo',
  percent: '%',
  count: 'essais',
}
const COUNTED: Record<string, string | undefined> = {
  messaging_teams_created: 'équipes',
  messaging_channels_created: 'canaux',
}

/** Quelques valeurs rondes autour de la valeur d'origine, dans les bornes permises. */
function suggestions(setting: SettingItem): string[] {
  const base = Number(setting.origin ?? setting.value)
  if (!base || !(setting.kind === 'xaf' || setting.kind in UNITS)) return []
  const values = [base / 2, base, base * 1.5, base * 2].map(Math.round)
  return [...new Set(values)]
    .filter((v) => v >= Math.max(setting.minimum, 1) && v <= setting.maximum)
    .map(String)
}

function Setting({
  setting,
  canManage,
  open: asked,
  onOpen,
  onClose,
  failure,
  save,
}: {
  setting: SettingItem
  canManage: boolean
  open: boolean
  onOpen: () => void
  onClose: () => void
  failure: string | null
  save: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const open = asked && canManage
  const label = settingLabel(setting.key)
  const shown = settingValue(setting.kind, setting.value)
  const toggle = setting.kind === 'yes_no'
  const text = (
    <span className="record-main">
      <strong>
        {label}
        {changed(setting) && (
          <span className="tag info" data-testid="setting-changed">
            Modifié
          </span>
        )}
      </strong>
      <span>{settingHelp(setting.key)}</span>
    </span>
  )
  const value = (
    <strong
      className={toggle ? 'sr-only' : setting.value === null ? 'unset' : undefined}
      data-testid="setting-value"
    >
      {shown}
    </strong>
  )
  return (
    <li data-testid="setting" data-key={setting.key} data-open={open || undefined}>
      {toggle && canManage ? (
        // L'interrupteur montre la valeur en vigueur ; le toucher demande d'abord pourquoi.
        <div className="setting">
          {text}
          {value}
          <button
            type="button"
            role="switch"
            className="switch"
            aria-checked={setting.value === '1'}
            aria-label={label}
            onClick={open ? onClose : onOpen}
            data-testid="setting-edit"
          />
        </div>
      ) : (
        <Row editable={canManage} onOpen={open ? onClose : onOpen} testId="setting-edit">
          {text}
          <span className="setting-value">
            {value}
            {toggle && <strong>{shown}</strong>}
          </span>
        </Row>
      )}
      {open && <Change setting={setting} failure={failure} save={save} onClose={onClose} />}
    </li>
  )
}

/** Changer sur place : la valeur, pourquoi, et le retour possible à la valeur d'origine. */
function Change({
  setting,
  failure,
  save,
  onClose,
}: {
  setting: SettingItem
  failure: string | null
  save: (body: Record<string, unknown>) => Promise<boolean>
  onClose: () => void
}) {
  const { kind, key, origin } = setting
  const numeric = kind === 'xaf' || kind in UNITS
  const written = (text: string | null) => (numeric ? groupDigits(text ?? '') : (text ?? ''))
  const [value, setValue] = useState(() =>
    kind === 'yes_no' ? (setting.value === '1' ? '0' : '1') : written(setting.value),
  )
  const [rationale, setRationale] = useState('')
  const [busy, setBusy] = useState(false)
  const sent = numeric ? value.replace(/\s/g, '') : value
  const nice = settingValue(kind, sent)
  const outcome = sent && /^\d+$/.test(sent) ? settingOutcome(key, nice) : undefined

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    if (await save({ key, value: sent, rationale })) onClose()
    else setBusy(false)
  }

  return (
    <form className="form setting-change" onSubmit={submit} data-testid="setting-form">
      {failure && (
        <p role="alert" className="notice" data-testid="setting-error">
          {failure}
        </p>
      )}
      {kind === 'yes_no' ? (
        <p>
          Passer à <strong>{nice}</strong>.
        </p>
      ) : kind === 'choice' ? (
        <Choice
          legend="Nouvelle valeur"
          name="value"
          value={value}
          onChange={setValue}
          options={(setting.choices ?? []).map((choice) => ({
            value: choice,
            label: settingValue('choice', choice),
          }))}
        />
      ) : numeric ? (
        <>
          <AmountField
            label="Nouvelle valeur"
            name="value"
            integer
            unit={kind === 'xaf' ? undefined : (COUNTED[setting.key] ?? UNITS[kind])}
            value={value}
            onChange={setValue}
          />
          <div className="chips" role="group" aria-label="Valeurs proposées">
            {suggestions(setting).map((v) => (
              <button
                key={v}
                type="button"
                className="chip"
                aria-pressed={v === sent}
                onClick={() => setValue(groupDigits(v))}
              >
                {groupDigits(v)}
              </button>
            ))}
          </div>
        </>
      ) : (
        <label>
          Nouvelle valeur
          <input
            name="value"
            type={kind === 'email' ? 'email' : 'text'}
            value={value}
            minLength={kind === 'text' ? setting.minimum : undefined}
            maxLength={setting.maximum}
            onChange={(e) => setValue(e.target.value)}
            required
          />
        </label>
      )}
      <Why
        placeholder="Ex. : décidé en réunion de direction"
        value={rationale}
        onChange={setRationale}
      />
      <FormFoot outcome={outcome} submit="Enregistrer" busy={busy} testId="setting-submit">
        <button type="button" className="button secondary" onClick={onClose}>
          Annuler
        </button>
        {origin != null && kind !== 'yes_no' && setting.value !== origin && (
          <button
            type="button"
            className="link-button"
            onClick={() => setValue(written(origin))}
            data-testid="setting-origin"
          >
            Revenir à la valeur d'origine ({settingValue(kind, origin)})
          </button>
        )}
      </FormFoot>
    </form>
  )
}
