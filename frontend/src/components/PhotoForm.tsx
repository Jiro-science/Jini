import { useState } from 'react'

import { setPhoto, uploadFile } from '../api'

const SIDE = 480

// Recadre au carré et réencode en JPEG léger : les métadonnées de l'appareil (lieu, modèle) ne
// sortent jamais du téléphone.
async function square(file: File): Promise<File> {
  const image = await createImageBitmap(file)
  const side = Math.min(image.width, image.height)
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIDE
  const context = canvas.getContext('2d')
  if (!context) throw new Error('canvas')
  const [x, y] = [(image.width - side) / 2, (image.height - side) / 3]
  context.drawImage(image, x, y, side, side, 0, 0, SIDE, SIDE)
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/jpeg', 0.85))
  if (!blob) throw new Error('jpeg')
  return new File([blob], 'photo.jpg', { type: 'image/jpeg' })
}

/** Sa photo dans l'organigramme : facultative, remplacée ou retirée quand on veut. */
export default function PhotoForm({
  present,
  onChanged,
}: {
  present: boolean
  onChanged: () => Promise<void>
}) {
  const [message, setMessage] = useState<string | null>(null)

  async function act(action: () => Promise<unknown>, done: string) {
    setMessage('Un instant…')
    try {
      await action()
      await onChanged()
      setMessage(done)
    } catch {
      setMessage('Photo refusée. Essayez une autre image (JPG ou PNG).')
    }
  }

  return (
    <div className="photo-form" data-testid="photo-form">
      <div className="actions">
        <label className="button secondary photo-pick">
          {present ? 'Changer la photo' : 'Ajouter une photo'}
          <input
            type="file"
            accept="image/jpeg,image/png"
            data-testid="photo-file"
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file)
                void act(
                  async () => setPhoto((await uploadFile(await square(file))).id),
                  'Votre photo est en place.',
                )
            }}
          />
        </label>
        {present && (
          <button
            type="button"
            className="button secondary"
            data-testid="photo-remove"
            onClick={() => void act(() => setPhoto(null), 'Votre photo est retirée.')}
          >
            Retirer
          </button>
        )}
      </div>
      {message && (
        <p role="status" data-testid="photo-message">
          {message}
        </p>
      )}
    </div>
  )
}
