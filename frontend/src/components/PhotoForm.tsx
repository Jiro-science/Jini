import { useState, type ReactNode } from 'react'

import { setPhoto, uploadFile } from '../api'
import FileDrop from './FileDrop'
import Icon from './Icon'
import { square } from './square'

const ACCEPT = 'image/jpeg,image/png'

/** Sa photo dans l'organigramme : facultative, remplacée ou retirée quand on veut. */
export default function PhotoForm({
  present,
  onChanged,
  children,
}: {
  present: boolean
  onChanged: () => Promise<void>
  /** L'avatar, qui porte un petit appareil photo. */
  children: ReactNode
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

  function choose(file: File | undefined) {
    if (!file) return
    void act(
      async () => setPhoto((await uploadFile(await square(file))).id),
      'Votre photo est en place.',
    )
  }
  const label = present ? 'Changer la photo' : 'Ajouter une photo'
  return (
    <>
      <label className="avatar-photo photo-pick" title={label}>
        {children}
        <span className="camera">
          <Icon name="camera" />
        </span>
        <span className="sr-only">{label}</span>
        <input
          type="file"
          accept={ACCEPT}
          data-testid="photo-avatar"
          onChange={(event) => choose(event.target.files?.[0])}
        />
      </label>
      <div className="photo-form" data-testid="photo-form">
        <FileDrop
          label={label}
          hint="JPG ou PNG, recadrée au carré"
          accept={ACCEPT}
          onFiles={([file]) => choose(file)}
          testId="photo-file"
        />
        {present && (
          <button
            type="button"
            className="link-button"
            data-testid="photo-remove"
            onClick={() => void act(() => setPhoto(null), 'Votre photo est retirée.')}
          >
            Retirer la photo
          </button>
        )}
        {message && (
          <p role="status" data-testid="photo-message">
            {message}
          </p>
        )}
      </div>
    </>
  )
}
