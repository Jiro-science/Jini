import { useEffect, useRef, useState, type DragEvent } from 'react'

import { FILE_ACCEPT } from '../api'
import Icon, { type IconName } from './Icon'
import { usePhone } from './usePhone'

type Way = 'camera' | 'photos' | 'document'

const WAYS: Record<Way, { label: string; icon: IconName; hue: string }> = {
  camera: { label: 'Appareil photo', icon: 'camera', hue: 'capital' },
  photos: { label: 'Photos', icon: 'photo', hue: 'finances' },
  document: { label: 'Document', icon: 'document', hue: 'signatures' },
}

const IMAGE = /^image\/|^\.(jpe?g|png|heic|heif)$/

/** Les types acceptés, séparés en images et en documents : ils décident des boutons à montrer. */
function split(accept: string) {
  const types = accept.split(',').map((type) => type.trim())
  const images = types.filter((type) => IMAGE.test(type))
  // Sur un téléphone, les types seuls (« image/png ») ouvrent la galerie ; une extension, les
  // fichiers.
  const gallery = images.filter((type) => type.startsWith('image/'))
  return {
    images: (gallery.length > 0 ? gallery : images).join(','),
    documents: types.filter((type) => !IMAGE.test(type)).join(','),
  }
}

// Plus lourd que ce que le serveur accepte : inutile de le lire, il sera refusé.
const READABLE = 25_000_000

/** Le fichier, gardé en mémoire dès qu'il est choisi. Un téléphone peut retirer l'accès à une photo
 * avant l'envoi : rien ne partirait, sans un mot. */
async function held(file: File): Promise<File> {
  if (file.size > READABLE) return file
  const { name, type, lastModified } = file
  return new File([await file.arrayBuffer()], name, { type, lastModified })
}

/**
 * Joindre un fichier, de la même façon partout dans Jini. Au téléphone : appareil photo, photos,
 * document, selon ce que l'écran accepte. À l'ordinateur : un bouton, ou un fichier glissé dans le
 * cadre. Le serveur garde ses propres contrôles (type réel, taille).
 *
 * `files` : ce qui est joint et partira avec le formulaire, montré avec « Remplacer » et
 * « Retirer » ; `onFiles` reçoit alors la liste entière. Sans `files`, chaque choix part aussitôt.
 */
export default function FileDrop({
  label = 'Joindre le justificatif',
  hint = 'Photo, PDF ou document, 20 Mo au plus',
  joined,
  accept = FILE_ACCEPT,
  files,
  multiple = false,
  required = false,
  onFiles,
  busy = false,
  testId,
}: {
  label?: string
  hint?: string
  /** Phrase sous le titre une fois le fichier joint. */
  joined?: string
  accept?: string
  files?: File[]
  multiple?: boolean
  required?: boolean
  onFiles: (files: File[]) => void
  busy?: boolean
  testId: string
}) {
  const phone = usePhone()
  // « Ajouter un autre fichier », au téléphone : les mêmes boutons, une nouvelle fois.
  const [adding, setAdding] = useState(false)
  const [unreadable, setUnreadable] = useState(false)
  const [over, setOver] = useState(false)
  const target = useRef<number | null>(null)
  const any = useRef<HTMLInputElement>(null)
  const camera = useRef<HTMLInputElement>(null)
  const photos = useRef<HTMLInputElement>(null)
  const documents = useRef<HTMLInputElement>(null)

  const { images, documents: papers } = split(accept)
  const ways: Way[] = [
    ...(images ? (['camera', 'photos'] as const) : []),
    ...(papers ? (['document'] as const) : []),
  ]
  const kept = files ?? []
  const choosing = kept.length === 0 || (phone && adding)

  async function receive(chosen: File[]) {
    const at = target.current
    target.current = null
    if (chosen.length === 0 || busy) return
    setAdding(false)
    setUnreadable(false)
    let added: File[]
    try {
      added = await Promise.all((multiple ? chosen : chosen.slice(0, 1)).map(held))
    } catch {
      setUnreadable(true)
      return
    }
    if (!files) onFiles(added)
    else if (at !== null) onFiles(kept.toSpliced(at, 1, ...added))
    else onFiles(multiple ? [...kept, ...added] : added)
  }

  const pick = (input: typeof any) => input.current?.click()
  function replace(at: number) {
    target.current = at
    if (!phone) return pick(any)
    // Tout de suite là où l'on choisit ; l'ancien fichier reste tant qu'aucun autre n'est pris.
    const photo = kept[at]?.type.startsWith('image/')
    pick(images && (photo || !papers) ? photos : documents)
  }
  function more() {
    target.current = null
    if (phone) setAdding(true)
    else pick(any)
  }

  const input = (ref: typeof any, id: string, types: string, capture = false) => (
    <input
      ref={ref}
      type="file"
      hidden
      multiple={multiple && !capture}
      accept={types}
      capture={capture ? 'environment' : undefined}
      disabled={busy}
      onChange={(event) => {
        const chosen = [...(event.target.files ?? [])]
        // Le même fichier, choisi de nouveau, doit compter.
        event.target.value = ''
        void receive(chosen)
      }}
      data-testid={id}
    />
  )

  const drag = {
    onDragOver: (event: DragEvent) => {
      if (!event.dataTransfer.types.includes('Files')) return
      event.preventDefault()
      setOver(true)
    },
    onDragLeave: (event: DragEvent) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false)
    },
    onDrop: (event: DragEvent) => {
      event.preventDefault()
      setOver(false)
      // Un « Remplacer » abandonné ne compte plus.
      target.current = null
      void receive([...event.dataTransfer.files])
    },
  }

  return (
    <div
      className="file-drop"
      role="group"
      aria-label={label}
      data-over={over || undefined}
      data-joined={!choosing || undefined}
      {...drag}
    >
      <p>
        <strong>{busy ? 'Envoi en cours…' : choosing ? label : 'Fichier joint'}</strong>
        <small>{choosing ? hint : joined}</small>
      </p>
      {unreadable && (
        <p role="alert" className="notice" data-testid="file-unreadable">
          Ce fichier n'a pas pu être lu. Choisissez-le de nouveau.
        </p>
      )}
      {choosing && phone && (
        <div className="file-ways">
          {ways.map((way) => (
            <button
              key={way}
              type="button"
              disabled={busy}
              onClick={() => pick({ camera, photos, document: documents }[way])}
              data-testid={`${testId}-${way}-button`}
            >
              <span className={`subject round hue-${WAYS[way].hue}`}>
                <Icon name={WAYS[way].icon} />
              </span>
              {WAYS[way].label}
            </button>
          ))}
        </div>
      )}
      {choosing && phone && adding && (
        <button type="button" className="link-button" onClick={() => setAdding(false)}>
          Annuler
        </button>
      )}
      {choosing && !phone && (
        <div className="file-choose">
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => pick(any)}
            data-testid={`${testId}-button`}
          >
            Choisir un fichier
          </button>
          <span>ou déposez le fichier ici</span>
        </div>
      )}
      {!choosing && (
        <ul>
          {kept.map((file, at) => (
            <Joined
              key={`${file.name} ${file.size} ${file.lastModified}`}
              file={file}
              onReplace={() => replace(at)}
              onRemove={() => onFiles(kept.toSpliced(at, 1))}
            />
          ))}
        </ul>
      )}
      {!choosing && multiple && (
        <button type="button" className="link-button" onClick={more} data-testid={`${testId}-more`}>
          Ajouter un autre fichier
        </button>
      )}
      {input(any, testId, accept)}
      {input(camera, `${testId}-camera`, images, true)}
      {input(photos, `${testId}-photos`, images)}
      {input(documents, `${testId}-document`, papers)}
      {required && <Missing empty={kept.length === 0} />}
    </div>
  )
}

/** Fichier obligatoire : le navigateur le dit au moment d'envoyer, comme pour un champ vide. */
function Missing({ empty }: { empty: boolean }) {
  const field = useRef<HTMLInputElement>(null)
  useEffect(() => field.current?.setCustomValidity(empty ? 'Choisissez un fichier.' : ''), [empty])
  return (
    <input
      ref={field}
      className="file-missing"
      type="text"
      inputMode="none"
      tabIndex={-1}
      aria-hidden
    />
  )
}

const KINDS: [RegExp, string][] = [
  [/\.(jpe?g|png|heic|heif)$/i, 'photo'],
  [/\.pdf$/i, 'PDF'],
  [/\.docx$/i, 'Word'],
  [/\.xlsx$/i, 'Excel'],
]

function weight(bytes: number): string {
  const megabytes = bytes / 1_000_000
  if (megabytes < 0.1) return `${Math.max(1, Math.round(bytes / 1000))} Ko`
  return `${megabytes.toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Mo`
}

function Joined({
  file,
  onReplace,
  onRemove,
}: {
  file: File
  onReplace: () => void
  onRemove: () => void
}) {
  const picture = useRef<HTMLCanvasElement>(null)
  // Une photo que le navigateur ne sait pas lire (HEIC) garde l'icône.
  const [readable, setReadable] = useState(file.type.startsWith('image/'))
  useEffect(() => {
    let gone = false
    // Dessinée, et non chargée par une adresse « blob: » : la CSP les refuse, et elle reste fermée.
    createImageBitmap(file)
      .then((photo) => {
        const canvas = picture.current
        if (canvas && !gone) {
          const side = Math.min(photo.width, photo.height)
          canvas
            .getContext('2d')
            ?.drawImage(
              photo,
              (photo.width - side) / 2,
              (photo.height - side) / 2,
              side,
              side,
              0,
              0,
              canvas.width,
              canvas.height,
            )
          canvas.dataset.drawn = ''
        }
        photo.close()
      })
      .catch(() => {
        if (!gone) setReadable(false)
      })
    return () => {
      gone = true
    }
  }, [file])
  const kind = KINDS.find(([names]) => names.test(file.name))?.[1]
  return (
    <li data-testid="file-joined">
      {readable ? (
        <canvas ref={picture} width={120} height={120} aria-hidden data-testid="file-preview" />
      ) : (
        <span className="subject round hue-signatures">
          <Icon name="document" />
        </span>
      )}
      <span>
        <strong>{file.name}</strong>
        <small>{[weight(file.size), kind].filter(Boolean).join(' · ')}</small>
      </span>
      <Icon name="check" />
      <span className="file-actions">
        <button
          type="button"
          className="link-button"
          onClick={onReplace}
          data-testid="file-replace"
        >
          Remplacer
        </button>
        <button type="button" className="link-button" onClick={onRemove} data-testid="file-remove">
          Retirer
        </button>
      </span>
    </li>
  )
}
