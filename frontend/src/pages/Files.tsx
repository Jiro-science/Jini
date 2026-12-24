import { useEffect, useState } from 'react'

import {
  ApiError,
  fetchMyFiles,
  fileLink,
  NotSignedInError,
  uploadFile,
  type StoredFile,
} from '../api'
import FileDrop from '../components/FileDrop'
import Help from '../components/Help'
import PageHeader from '../components/PageHeader'
import { RecordRow } from '../components/Records'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Mes justificatifs (#21, SPEC §4.7) : téléverser depuis l'ordinateur ou le téléphone (photo),
// voir ses fichiers, les ouvrir par un lien temporaire à usage unique. Le serveur vérifie le type
// réel et la taille ; chacun ne voit que ses propres fichiers.

const TOO_LARGE = 'Fichier trop volumineux (20 Mo au plus).'

const ERRORS: Record<string, string> = {
  file_type_refused: 'Format refusé. Formats admis : PDF, JPG, PNG, HEIC, DOCX, XLSX.',
  file_type_mismatch: 'Le contenu du fichier ne correspond pas à son extension : il est refusé.',
  file_too_large: TOO_LARGE,
  file_empty: 'Ce fichier est vide.',
  upload_too_slow: 'L’envoi s’est arrêté en route. Vérifiez la connexion et recommencez.',
  storage_unavailable: 'Le stockage est indisponible. Réessayez plus tard.',
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    const known = error.code ? ERRORS[error.code] : undefined
    if (known) return known
    if (error.status === 413) return TOO_LARGE
    if (error.status === 429) return 'Trop de fichiers envoyés. Réessayez dans une minute.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })

function size(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} ko`
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} Mo`
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; files: StoredFile[] }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function Files() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchMyFiles(controller.signal),
      (files) => setState({ type: 'ready', files }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
    })
    return () => controller.abort()
  }, [])

  async function upload(files: File[]) {
    setBusy(true)
    setFailure(null)
    try {
      for (const file of files) {
        const stored = await uploadFile(file)
        setState((current) =>
          current.type === 'ready' ? { type: 'ready', files: [stored, ...current.files] } : current,
        )
      }
    } catch (error) {
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else setFailure(message(error))
    } finally {
      setBusy(false)
    }
  }

  async function open(file: StoredFile) {
    setFailure(null)
    try {
      // Lien valable quelques secondes, servi une seule fois. À part : dans l'application
      // installée, un PDF prendrait la place de Jini.
      window.open(await fileLink(file.id), '_blank', 'noopener')
    } catch (error) {
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else setFailure(message(error))
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Mes fichiers envoyés"
        help={<Help section="justificatifs" />}
        lead="Les reçus et documents que vous avez joints dans Jini. Vous seul voyez cette liste."
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && (
        <>
          <FileDrop
            label="Ajouter un fichier"
            hint="Photo, PDF, Word ou Excel, 20 Mo au plus"
            busy={busy}
            multiple
            onFiles={(files) => void upload(files)}
            testId="file-input"
          />
          {failure && (
            <p role="alert" data-testid="file-error">
              {failure}
            </p>
          )}
          {state.files.length === 0 ? (
            <p data-testid="files-empty">Aucun fichier pour l'instant.</p>
          ) : (
            <div className="panel">
              <ul className="records" data-testid="files">
                {state.files.map((file) => (
                  <RecordRow
                    key={file.id}
                    testId="file"
                    title={file.name}
                    date={DATE.format(new Date(file.uploaded_at))}
                    status={{ label: file.kind.toUpperCase() }}
                    amount={size(file.size_bytes)}
                    onOpen={() => void open(file)}
                  />
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </main>
  )
}
