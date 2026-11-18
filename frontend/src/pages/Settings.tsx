import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  changeSetting,
  fetchAccount,
  fetchSettings,
  NotSignedInError,
  type SettingItem,
  type SettingsView,
} from '../api'
import { settingLabel, settingValue } from '../labels'
import Circuits from '../components/Circuits'
import Templates from '../components/Templates'
import Help from '../components/Help'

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
): Promise<{ view: SettingsView; canManage: boolean }> {
  const [view, account] = await Promise.all([
    fetchSettings(signal),
    fetchAccount(signal).catch(() => null),
  ])
  return { view, canManage: account?.permissions.includes('settings.manage') ?? false }
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: SettingsView; canManage: boolean }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function SettingsPage() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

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

  return (
    <main className="page">
      <h1>
        Réglages <Help section="reglages" />
      </h1>
      <p className="subtitle">
        Seuils et délais de Jini. Ils restent réglables tant qu'une règle n'est pas arrêtée ; le
        Président les change avec un pourquoi, et chaque changement est tracé.
      </p>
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
          <ul className="list" data-testid="settings">
            {state.view.settings.map((setting) => (
              <Setting
                key={setting.key}
                setting={setting}
                canManage={state.canManage}
                save={save}
              />
            ))}
          </ul>
          <Circuits canManage={state.canManage} />
          <Templates canManage={state.canManage} />
          {state.view.history.length > 0 && (
            <details>
              <summary>Historique ({state.view.history.length})</summary>
              <ul className="list">
                {state.view.history.map((change, index) => (
                  <li key={`${change.changed_at}-${index}`}>
                    <small>
                      {DATE.format(new Date(change.changed_at))} · {settingLabel(change.key)} :{' '}
                      {change.value} · {change.changed_by} · {change.rationale}
                    </small>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </main>
  )
}

function Setting({
  setting,
  canManage,
  save,
}: {
  setting: SettingItem
  canManage: boolean
  save: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [open, setOpen] = useState(false)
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
      <div>
        <strong>{settingLabel(setting.key)}</strong>
        <br />
        <span data-testid="setting-value">{settingValue(setting.kind, setting.value)}</span>{' '}
        <span className={setting.source === 'jini' ? 'pill info' : 'pill'}>
          {setting.source === 'jini' ? 'réglé dans Jini' : 'valeur par défaut'}
        </span>
      </div>
      {canManage && !open && (
        <button
          type="button"
          className="button secondary"
          data-testid="setting-edit"
          onClick={() => setOpen(true)}
        >
          Modifier
        </button>
      )}
      {open && (
        <form className="form" onSubmit={submit} data-testid="setting-form">
          <label>
            Valeur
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
            ) : setting.kind === 'email' || setting.kind === 'text' ? (
              <input
                name="value"
                type={setting.kind === 'email' ? 'email' : 'text'}
                maxLength={setting.maximum}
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
            <button type="button" className="button secondary" onClick={() => setOpen(false)}>
              Annuler
            </button>
          </div>
        </form>
      )}
    </li>
  )
}
