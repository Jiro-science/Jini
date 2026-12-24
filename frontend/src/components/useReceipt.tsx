import { useCallback, useState } from 'react'

import { receiptLink, type ReceiptModule, type StoredFile } from '../api'
import Dialog from './Dialog'

// Formats que le navigateur sait afficher dans la page ; un PDF s'ouvre dans un onglet, le reste
// se télécharge.
const IMAGES = ['jpeg', 'jpg', 'png']

/** Ouvrir un justificatif : une image dans la page, le reste dans un onglet. */
export function useReceipt(module: ReceiptModule, id: string) {
  const [failed, setFailed] = useState(false)
  const [shown, setShown] = useState<{ name: string; url: string } | null>(null)

  async function open(file: StoredFile) {
    setFailed(false)
    try {
      // Lien valable quelques secondes, servi une seule fois.
      const url = await receiptLink(module, id, file.id)
      if (IMAGES.includes(file.kind)) setShown({ name: file.name, url })
      else window.open(url, '_blank', 'noopener')
    } catch {
      setFailed(true)
    }
  }

  const viewer = shown && (
    <Dialog label={shown.name} variant="viewer" onClose={() => setShown(null)}>
      <h2>{shown.name}</h2>
      <img src={shown.url} alt={shown.name} />
    </Dialog>
  )
  const fail = useCallback(() => setFailed(true), [])
  return { open, failed, fail, viewer }
}
