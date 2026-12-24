import { useRef, useState } from 'react'

import Dialog from '../components/Dialog'
import Icon, { type IconName } from '../components/Icon'
import { usePhone } from '../components/usePhone'
import { CAMERA_ACCEPT, DOCUMENT_ACCEPT, PHOTO_ACCEPT } from '../api'
import Menu from './Menu'

/** Ce qui ne vient pas de l'appareil : une fenêtre de Jini s'ouvre. */
export type Join = 'vault' | 'poll' | 'banner'
type Choice = Join | 'camera' | 'photos' | 'document'

const CHOICES: Record<Choice, { label: string; from?: string; icon: IconName; hue: string }> = {
  camera: { label: 'Appareil photo', icon: 'camera', hue: 'capital' },
  photos: { label: 'Photos', icon: 'photo', hue: 'finances' },
  document: { label: 'Document', from: 'du téléphone', icon: 'document', hue: 'signatures' },
  vault: { label: 'Depuis Jini', from: 'coffre-fort', icon: 'vault', hue: 'documents' },
  poll: { label: 'Sondage', icon: 'poll', hue: 'expenses' },
  banner: { label: 'Bandeau', from: 'en haut', icon: 'megaphone', hue: 'payslips' },
}

/**
 * Le trombone et, au téléphone, l'appareil photo à côté. Au téléphone un panneau monte du bas ; à
 * l'ordinateur un petit menu s'ouvre au-dessus, sans « Appareil photo ».
 */
export default function Attach({
  joins,
  onFiles,
  onJoin,
}: {
  joins: readonly Join[]
  onFiles: (files: File[]) => void
  onJoin: (join: Join) => void
}) {
  const phone = usePhone()
  const [open, setOpen] = useState(false)
  const camera = useRef<HTMLInputElement>(null)
  const photos = useRef<HTMLInputElement>(null)
  const documents = useRef<HTMLInputElement>(null)

  function choose(choice: Choice) {
    setOpen(false)
    // Dans le même geste : le navigateur n'ouvre un choix de fichier que sur un toucher.
    if (choice === 'camera') camera.current?.click()
    else if (choice === 'photos') photos.current?.click()
    else if (choice === 'document') documents.current?.click()
    else onJoin(choice)
  }

  const choices: Choice[] = [
    ...(phone ? (['camera'] as const) : []),
    'photos',
    'document',
    ...joins,
  ]
  const round = (choice: Choice) => (
    <span className={`subject round hue-${CHOICES[choice].hue}`}>
      <Icon name={CHOICES[choice].icon} />
    </span>
  )
  const picker = (
    ref: typeof camera,
    name: 'camera' | 'photos' | 'document',
    accept: string,
    capture = false,
  ) => (
    <input
      ref={ref}
      type="file"
      hidden
      multiple={!capture}
      accept={accept}
      capture={capture ? 'environment' : undefined}
      onChange={(event) => {
        onFiles([...(event.target.files ?? [])])
        event.target.value = ''
      }}
      data-testid={`files-${name}`}
    />
  )

  return (
    <>
      {phone ? (
        <>
          <button
            type="button"
            className="icon-button"
            aria-label="Joindre"
            aria-haspopup="dialog"
            onClick={() => setOpen(true)}
            data-testid="attach"
          >
            <Icon name="clip" />
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="Prendre une photo"
            onClick={() => choose('camera')}
            data-testid="open-camera"
          >
            <Icon name="camera" />
          </button>
        </>
      ) : (
        <Menu
          label="Joindre"
          title="Joindre"
          className="icon-button"
          entries={choices.map((key) => ({
            key,
            label: CHOICES[key].label,
            mark: round(key),
            onChoose: () => choose(key),
          }))}
          testId="attach"
        >
          <Icon name="clip" />
        </Menu>
      )}
      {picker(camera, 'camera', CAMERA_ACCEPT, true)}
      {picker(photos, 'photos', PHOTO_ACCEPT)}
      {picker(documents, 'document', DOCUMENT_ACCEPT)}
      {open && (
        <Dialog label="Joindre" onClose={() => setOpen(false)} testId="attach-panel">
          <div className="form attach-panel">
            <h2>Joindre</h2>
            <p className="discreet">Photo, PDF, Word ou Excel, 20 Mo au plus</p>
            <div className="attach-choices">
              {choices.map((key) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => choose(key)}
                  data-testid={`attach-${key}`}
                >
                  {round(key)}
                  <strong>{CHOICES[key].label}</strong>
                  {CHOICES[key].from && <small>{CHOICES[key].from}</small>}
                </button>
              ))}
            </div>
            <button type="button" className="attach-cancel" onClick={() => setOpen(false)}>
              Annuler
            </button>
          </div>
        </Dialog>
      )}
    </>
  )
}
