import { useEffect, useRef, useState, type ReactNode } from 'react'

import Icon from '../components/Icon'
import { setReceipts, type Overview, type ReadingPreferences } from './api'
import {
  deviceState,
  disableDevice,
  enableDevice,
  silenceEverywhere,
  type DeviceState,
} from './device'
import { changePreferences, usePreferences } from './prefs'

const DEVICE_TEXT: Record<DeviceState, string> = {
  on: 'Cet appareil vous prévient, même quand Jini est fermé.',
  off: 'Soyez prévenu sur cet appareil, même quand Jini est fermé.',
  blocked:
    'Les notifications de Jini sont bloquées dans ce navigateur. Autorisez-les dans ses réglages, puis revenez ici.',
  install:
    "Sur iPhone, ajoutez d'abord Jini à l'écran d'accueil (bouton Partager, puis « Sur l'écran d'accueil »), ouvrez-le de là et revenez ici.",
  unavailable: 'Ce navigateur ne permet pas les notifications.',
}

export default function Preferences({
  overview,
  onClose,
  onChanged,
}: {
  overview: Overview
  onClose: () => void
  onChanged: () => void
}) {
  const [device, setDevice] = useState<DeviceState | null>(null)
  const [failure, setFailure] = useState(false)
  const [silent, setSilent] = useState(false)
  const key = overview.push_key
  const prefs = usePreferences()

  useEffect(() => {
    deviceState().then(setDevice, () => setDevice('unavailable'))
  }, [])

  function run(action: () => Promise<unknown>) {
    setFailure(false)
    action().catch(() => setFailure(true))
  }

  const change = (choice: Partial<ReadingPreferences>) => run(() => changePreferences(choice))

  // Au téléphone, l'écran remplace la liste : le lecteur d'écran et le clavier y vont aussi.
  const title = useRef<HTMLHeadingElement>(null)
  useEffect(() => title.current?.focus(), [])

  return (
    <section
      className="messaging-preferences"
      aria-labelledby="preferences-title"
      data-testid="messaging-preferences"
    >
      <header>
        <span className="subject-tile" aria-hidden>
          <Icon name="settings" />
        </span>
        <div>
          <h2 id="preferences-title" ref={title} tabIndex={-1}>
            Préférences de la messagerie
          </h2>
          <p>Rien que pour vous, sur tous vos appareils ; les autres ne voient pas ces choix.</p>
        </div>
        <button
          type="button"
          className="button secondary"
          onClick={onClose}
          data-testid="preferences-close"
        >
          Fermer
        </button>
      </header>
      {failure && (
        <p className="notice" role="alert">
          Ce n'est pas passé. Réessayez dans un instant.
        </p>
      )}

      <h3>Écrire</h3>
      <div className="card">
        <Look
          legend="Quand j'appuie sur Entrée"
          name="enter"
          value={prefs.enter_sends ? 'send' : 'line'}
          onChange={(enter) => change({ enter_sends: enter === 'send' })}
          options={[
            { value: 'send', label: 'Envoyer le message', picture: <b>Entrée = Envoyer</b> },
            {
              value: 'line',
              label: 'Aller à la ligne',
              help: 'Ctrl + Entrée pour envoyer',
              picture: <b>Entrée = À la ligne</b>,
            },
          ]}
        />
        <p className="discreet">
          Ce choix vaut sur un ordinateur. Au téléphone, Entrée va toujours à la ligne et le bouton
          envoie le message.
        </p>
      </div>

      <h3>Lire</h3>
      <div className="card">
        <Look
          legend="Densité des messages"
          name="density"
          value={prefs.density}
          onChange={(density) => change({ density })}
          options={[
            { value: 'airy', label: 'Aérée', picture: <Lines count={3} dots /> },
            {
              value: 'compact',
              label: 'Compacte',
              help: "Plus de messages à l'écran",
              picture: <Lines count={4} dots />,
            },
          ]}
        />
        <Look
          legend="En ouvrant une conversation, aller au"
          name="opening"
          value={prefs.opening}
          onChange={(opening) => change({ opening })}
          options={[
            {
              value: 'last_read',
              label: 'Dernier message lu',
              picture: <Lines count={3} mark="middle" />,
            },
            {
              value: 'newest',
              label: 'Message le plus récent',
              picture: <Lines count={3} mark="end" />,
            },
          ]}
        />
      </div>

      <h3>Liste des conversations</h3>
      <div className="card">
        <Toggle
          title="Aperçu des messages"
          help="Le début du dernier message, sous chaque conversation"
          on={prefs.show_excerpt}
          onChange={(on) => change({ show_excerpt: on })}
          testId="preference-excerpt"
        />
        <Toggle
          title="Heure des messages"
          help="À droite de chaque conversation"
          on={prefs.show_time}
          onChange={(on) => change({ show_time: on })}
          testId="preference-time"
        />
      </div>

      <h3>Ce que je montre</h3>
      <div className="card">
        <Toggle
          title="Montrer quand j'ai lu un message"
          help="Désactivé, vous ne voyez plus non plus le « Vu » des autres."
          on={overview.read_receipts}
          onChange={() =>
            run(async () => {
              await setReceipts(!overview.read_receipts)
              onChanged()
            })
          }
          testId="receipts"
        />
        <Toggle
          title="Montrer quand j'écris"
          help="Désactivé, vous ne voyez plus non plus quand les autres écrivent."
          on={prefs.show_typing}
          onChange={(on) => change({ show_typing: on })}
          testId="preference-typing"
        />
      </div>

      <h3>Notifications</h3>
      <div className="card notifications">
        {key === null ? (
          <p>Les notifications ne sont pas encore configurées sur ce serveur.</p>
        ) : (
          device && (
            <>
              <p>{DEVICE_TEXT[device]}</p>
              {device === 'off' && (
                <button
                  type="button"
                  className="button"
                  onClick={() => run(async () => setDevice(await enableDevice(key)))}
                  data-testid="device-on"
                >
                  Me prévenir sur cet appareil
                </button>
              )}
              {device === 'on' && (
                <button
                  type="button"
                  className="button secondary"
                  onClick={() =>
                    run(async () => {
                      await disableDevice()
                      setDevice('off')
                    })
                  }
                  data-testid="device-off"
                >
                  Ne plus me prévenir ici
                </button>
              )}
              <button
                type="button"
                className="button secondary"
                onClick={() =>
                  run(async () => {
                    await silenceEverywhere()
                    setDevice(await deviceState())
                    setSilent(true)
                  })
                }
                data-testid="devices-silence"
              >
                Couper sur tous mes appareils
              </button>
              {silent && (
                <p role="status">
                  Plus aucun appareil ne reçoit vos notifications. Réactivez-les sur ceux que vous
                  gardez.
                </p>
              )}
              <p className="discreet">
                Téléphone perdu ou volé ? Coupez tout ici, puis prévenez le Président. La
                notification montre le nom de la personne et le début du message.
              </p>
            </>
          )
        )}
      </div>
    </section>
  )
}

/** Deux cartes avec un petit dessin de ce que chacune donne. */
function Look<T extends string>({
  legend,
  name,
  value,
  options,
  onChange,
}: {
  legend: string
  name: string
  value: T
  options: { value: T; label: string; help?: string; picture: ReactNode }[]
  onChange: (value: T) => void
}) {
  return (
    <fieldset className="look">
      <legend>{legend}</legend>
      <div>
        {options.map((option) => (
          <label key={option.value}>
            <span className="look-picture" aria-hidden>
              {option.picture}
            </span>
            <input
              type="radio"
              name={`preference-${name}`}
              checked={value === option.value}
              onChange={() => onChange(option.value)}
              data-testid={`preference-${name}-${option.value}`}
            />
            <span>
              <strong>{option.label}</strong>
              {option.help && <small>{option.help}</small>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

const WIDTHS = [68, 50, 60, 44]

function Lines({
  count,
  dots = false,
  mark,
}: {
  count: number
  dots?: boolean
  mark?: 'middle' | 'end'
}) {
  return (
    <span className="look-lines" data-mark={mark} data-tight={count > 3 || undefined}>
      {WIDTHS.slice(0, count).map((width) => (
        <i key={width} data-dot={dots || undefined} style={{ width: `${width}%` }} />
      ))}
    </span>
  )
}

function Toggle({
  title,
  help,
  on,
  onChange,
  testId,
}: {
  title: string
  help: string
  on: boolean
  onChange: (on: boolean) => void
  testId: string
}) {
  return (
    <div className="toggle-line">
      <div>
        <strong id={`${testId}-title`}>{title}</strong>
        <small id={`${testId}-help`}>{help}</small>
      </div>
      <button
        type="button"
        role="switch"
        className="switch"
        aria-checked={on}
        aria-labelledby={`${testId}-title`}
        aria-describedby={`${testId}-help`}
        onClick={() => onChange(!on)}
        data-testid={testId}
      />
    </div>
  )
}
