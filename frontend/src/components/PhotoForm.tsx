import { useState, type ReactNode } from 'react'

import { setPhoto, uploadFile } from '../api'
import Icon from './Icon'
import { square } from './square'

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

  const input = (testId: string) => (
    <input
      type="file"
      accept="image/jpeg,image/png"
      data-testid={testId}
      onChange={(event) => {
        const file = event.target.files?.[0]
        if (file)
          void act(
            async () => setPhoto((await uploadFile(await square(file))).id),
            'Votre photo est en place.',
          )
      }}
    />
  )
  const label = present ? 'Changer la photo' : 'Ajouter une photo'
  return (
    <>
      <label className="avatar-photo photo-pick" title={label}>
        {children}
        <span className="camera">
          <Icon name="camera" />
        </span>
        <span className="sr-only">{label}</span>
        {input('photo-avatar')}
      </label>
      <div className="photo-form" data-testid="photo-form">
        <div className="actions">
          <label className="button secondary photo-pick">
            {label}
            {input('photo-file')}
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
    </>
  )
}
