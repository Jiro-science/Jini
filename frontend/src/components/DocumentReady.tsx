import { fileLink, type StoredFile } from '../api'
import { readyDocumentHref } from '../readyDocument'

/** Un document que Jini vient de créer : le faire signer, le lire, ou le ranger. */
export default function DocumentReady({
  file,
  title,
  signers,
  testId,
  onFailure,
}: {
  file: StoredFile
  title: string
  // Signataires déjà connus (les deux parties d'une cession).
  signers?: string[]
  testId: string
  onFailure: (error: unknown) => void
}) {
  const ready = { id: file.id, title, signers }
  return (
    <div className="done" data-testid={testId}>
      <p className="notice" role="status">
        <strong>{title}</strong> est prêt. Il se trouve aussi dans vos fichiers.
      </p>
      <div className="actions">
        <a className="button" href={readyDocumentHref('/signatures', ready)}>
          Faire signer
        </a>
        <button
          type="button"
          className="button secondary"
          onClick={() =>
            void fileLink(file.id)
              .then((url) => window.open(url, '_blank', 'noopener'))
              .catch(onFailure)
          }
        >
          Lire le PDF
        </button>
        <a className="button secondary" href={readyDocumentHref('/coffre-fort', ready)}>
          Ranger dans Documents
        </a>
      </div>
    </div>
  )
}
