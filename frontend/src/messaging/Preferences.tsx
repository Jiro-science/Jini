import { useEffect, useState } from 'react'

import Dialog from '../components/Dialog'
import { setReceipts, type Overview } from './api'
import {
  deviceState,
  disableDevice,
  enableDevice,
  silenceEverywhere,
  type DeviceState,
} from './device'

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

  useEffect(() => {
    deviceState().then(setDevice, () => setDevice('unavailable'))
  }, [])

  function run(action: () => Promise<unknown>) {
    setFailure(false)
    action().catch(() => setFailure(true))
  }

  return (
    <Dialog label="Réglages de la messagerie" onClose={onClose} testId="messaging-preferences">
      <div className="form">
        <h2>Réglages de la messagerie</h2>
        <h3>Notifications</h3>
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
                Téléphone perdu ou volé ? Coupez tout ici, puis prévenez le Président. La
                notification montre le nom de la personne et le début du message.
              </p>
            </>
          )
        )}
        <h3>« Vu »</h3>
        <label className="check">
          <input
            type="checkbox"
            checked={overview.read_receipts}
            onChange={() =>
              run(async () => {
                await setReceipts(!overview.read_receipts)
                onChanged()
              })
            }
            data-testid="receipts"
          />
          Montrer quand j'ai lu un message
        </label>
        <p className="discreet">
          Si vous le désactivez, vous ne voyez plus non plus le « Vu » des autres.
        </p>
        {failure && (
          <p className="notice" role="alert">
            Ce n'est pas passé. Réessayez dans un instant.
          </p>
        )}
      </div>
    </Dialog>
  )
}
