import { useState, type ReactNode } from 'react'

import { PASSKEY_SETUP_URL } from '../api'
import Dialog from './Dialog'
import Icon, { type IconName } from './Icon'
import { usePhone } from './usePhone'

type Device = 'this' | 'phone' | 'computer'

const DEVICES: { device: Device; icon: IconName; title: string; hint: string }[] = [
  {
    device: 'phone',
    icon: 'phone',
    title: 'Un téléphone ou une tablette',
    hint: 'Avec un QR code à scanner.',
  },
  {
    device: 'this',
    icon: 'key',
    title: "L'appareil que j'utilise",
    hint: "Avec son empreinte, son visage ou son code d'écran.",
  },
  {
    device: 'computer',
    icon: 'computer',
    title: 'Un autre ordinateur',
    hint: 'Votre téléphone y ouvre Jini.',
  },
]

const STEPS: Record<Device, ReactNode[]> = {
  phone: [
    'Allumez le Bluetooth des deux appareils, puis choisissez « Continuer ».',
    <>
      Quand cet appareil demande où enregistrer la passkey, choisissez{' '}
      <strong>téléphone ou tablette</strong> (parfois sous « Autres options »).
    </>,
    "Scannez le QR code avec l'appareil photo du téléphone, puis confirmez sur le téléphone.",
  ],
  this: [
    'Choisissez « Continuer », puis suivez votre appareil : empreinte, visage ou code.',
    <>
      S'il demande où enregistrer la passkey, <strong>votre compte Google ou iCloud</strong> la rend
      aussi disponible sur vos autres appareils reliés à ce compte.
    </>,
  ],
  computer: [
    'Sur cet autre ordinateur, ouvrez Jini et choisissez « Se connecter ».',
    <>
      Quand il demande votre passkey, choisissez <strong>téléphone ou tablette</strong>, puis
      scannez le QR code avec un téléphone déjà ajouté.
    </>,
    "C'est votre ordinateur, à vous seul ? Une fois connecté, ajoutez-le ici, dans « Mon compte ».",
  ],
}

/** Ajouter un appareil de confiance (ADR-0065) : Zitadel enregistre la passkey, Jini explique le
 * geste qui convient à l'appareil. */
export default function AddDevice({
  onLeave,
  onClose,
}: {
  onLeave: () => void
  onClose: () => void
}) {
  const [device, setDevice] = useState<Device | null>(null)
  // Au téléphone, c'est d'abord lui que l'on ajoute.
  const phone = usePhone()
  const devices = phone
    ? DEVICES.toSorted((a, b) => Number(b.device === 'this') - Number(a.device === 'this'))
    : DEVICES
  return (
    <Dialog label="Ajouter un appareil" onClose={onClose} testId="add-device">
      <div className="sheet">
        <div className="sheet-body">
          <h2>Ajouter un appareil</h2>
          {device === null ? (
            <>
              <p>Lequel doit pouvoir ouvrir Jini ?</p>
              <div className="devices">
                {devices.map((d) => (
                  <button
                    key={d.device}
                    type="button"
                    className="device"
                    onClick={() => setDevice(d.device)}
                    data-testid={`device-${d.device}`}
                  >
                    <Icon name={d.icon} />
                    <span>
                      <strong>{d.title}</strong>
                      <small>{d.hint}</small>
                    </span>
                  </button>
                ))}
              </div>
              <p className="discreet">N'ajoutez jamais un ordinateur partagé.</p>
            </>
          ) : (
            <>
              <ol className="guide-steps" data-testid="device-steps">
                {STEPS[device].map((step, index) => (
                  <li key={index}>
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
              <div className="actions">
                {device !== 'computer' && (
                  <a
                    className="button"
                    href={PASSKEY_SETUP_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={onLeave}
                    data-testid="passkey-setup-link"
                  >
                    Continuer
                  </a>
                )}
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setDevice(null)}
                  data-testid="device-back"
                >
                  Retour
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </Dialog>
  )
}
