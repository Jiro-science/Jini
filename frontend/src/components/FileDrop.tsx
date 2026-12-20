import { useState } from 'react'

import { FILE_ACCEPT } from '../api'
import Icon, { type IconName } from './Icon'

/**
 * Choisir une photo ou un fichier, sur ordinateur comme sur téléphone (où le système propose
 * l'appareil photo ou les fichiers). `onFiles` reçoit les fichiers choisis.
 */
export default function FileDrop({
  label = 'Joindre le justificatif',
  hint = 'Photo, PDF ou document, 20 Mo au plus',
  accept = FILE_ACCEPT,
  icon = 'camera',
  onFiles,
  busy = false,
  testId,
}: {
  label?: string
  hint?: string
  accept?: string
  icon?: IconName
  onFiles: (files: File[]) => void
  busy?: boolean
  testId: string
}) {
  const [names, setNames] = useState<string[]>([])
  return (
    <label className="file-drop">
      <Icon name={icon} />
      <span>
        <strong>{busy ? 'Envoi en cours…' : label}</strong>
        <small>{names.length > 0 ? names.join(', ') : hint}</small>
      </span>
      <input
        type="file"
        multiple
        accept={accept}
        disabled={busy}
        onChange={(event) => {
          const files = Array.from(event.target.files ?? [])
          if (files.length === 0) return
          setNames(files.map((file) => file.name))
          onFiles(files)
        }}
        data-testid={testId}
      />
    </label>
  )
}
