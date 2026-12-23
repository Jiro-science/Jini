import { useState } from 'react'

import { setPhoto, uploadFile } from '../api'
import { square } from './square'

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
