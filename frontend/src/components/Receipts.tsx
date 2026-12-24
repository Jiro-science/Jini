import { useEffect, useState } from 'react'

import { fetchReceipts, receiptLink, type ReceiptModule, type StoredFile } from '../api'
import Dialog from './Dialog'
import FileDrop from './FileDrop'
import Icon from './Icon'

// Formats que le navigateur sait afficher dans la page ; un PDF s'ouvre dans un onglet, le reste
// se télécharge.
const IMAGES = ['jpeg', 'jpg', 'png']

/** Justificatifs d'une dépense ou d'un bien : les voir, les ouvrir, en ajouter. */
export default function Receipts({
  module,
  id,
  count,
  onAdd,
}: {
  module: ReceiptModule
  id: string
  count: number
  onAdd?: (files: File[]) => Promise<boolean>
}) {
  const [files, setFiles] = useState<StoredFile[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [shown, setShown] = useState<{ name: string; url: string } | null>(null)

  useEffect(() => {
    if (count === 0) return
    const controller = new AbortController()
    fetchReceipts(module, id, controller.signal)
      .then(setFiles)
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true)
      })
    return () => controller.abort()
  }, [module, id, count])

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

  async function add(chosen: File[]) {
    if (!onAdd) return
    setBusy(true)
    await onAdd(chosen)
    setBusy(false)
  }

  return (
    <section className="receipts">
      <h3>Justificatifs</h3>
      {count === 0 && <p className="missing">Aucun justificatif pour l'instant.</p>}
      {failed && <p role="alert">Justificatif indisponible. Réessayez dans un instant.</p>}
      {count > 0 &&
        files?.map((file) => (
          <button
            key={file.id}
            type="button"
            className="receipt"
            onClick={() => void open(file)}
            data-testid="receipt-open"
          >
            <Icon name="expenses" />
            <span>
              <strong>{file.name}</strong>
              <small>Voir le document</small>
            </span>
          </button>
        ))}
      {onAdd && (
        <FileDrop
          key={count}
          label={count > 0 ? 'Ajouter un autre justificatif' : 'Ajouter un justificatif'}
          busy={busy}
          multiple
          onFiles={(chosen) => void add(chosen)}
          testId="receipt-add"
        />
      )}
      {shown && (
        <Dialog label={shown.name} variant="viewer" onClose={() => setShown(null)}>
          <h2>{shown.name}</h2>
          <img src={shown.url} alt={shown.name} />
        </Dialog>
      )}
    </section>
  )
}
