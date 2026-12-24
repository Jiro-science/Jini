import { useEffect, useState } from 'react'

import { fetchReceipts, type ReceiptModule, type StoredFile } from '../api'
import FileDrop from './FileDrop'
import Icon from './Icon'
import { useReceipt } from './useReceipt'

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
  const { open, failed, fail, viewer } = useReceipt(module, id)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (count === 0) return
    const controller = new AbortController()
    fetchReceipts(module, id, controller.signal)
      .then(setFiles)
      .catch(() => {
        if (!controller.signal.aborted) fail()
      })
    return () => controller.abort()
  }, [module, id, count, fail])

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
      {viewer}
    </section>
  )
}
