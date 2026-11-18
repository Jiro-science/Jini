import { useEffect, useState, type ChangeEvent } from 'react'

import {
  ApiError,
  FILE_ACCEPT,
  fetchMyFiles,
  fileLink,
  NotSignedInError,
  uploadFile,
  type StoredFile,
} from '../api'
import Help from '../components/Help'

// Mes justificatifs (#21, SPEC §4.7) : téléverser depuis l'ordinateur ou le téléphone (photo),
// voir ses fichiers, les ouvrir par un lien temporaire à usage unique. Le serveur vérifie le type
// réel et la taille ; chacun ne voit que ses propres fichiers.

const TOO_LARGE = 'Fichier trop volumineux (20 Mo au plus).'

const ERRORS: Record<string, string> = {
  file_type_refused: 'Format refusé. Formats admis : PDF, JPG, PNG, HEIC, DOCX, XLSX.',
  file_type_mismatch: 'Le contenu du fichier ne correspond pas à son extension : il est refusé.',
  file_too_large: TOO_LARGE,
  file_empty: 'Ce fichier est vide.',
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

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })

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
    fetchMyFiles(controller.signal)
      .then((files) => setState({ type: 'ready', files }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget
    const file = input.files?.[0]
    if (!file) return
    setBusy(true)
    setFailure(null)
    try {
      const stored = await uploadFile(file)
      setState((current) =>
        current.type === 'ready' ? { type: 'ready', files: [stored, ...current.files] } : current,
      )
    } catch (error) {
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else setFailure(message(error))
    } finally {
      input.value = ''
      setBusy(false)
    }
  }

  async function open(file: StoredFile) {
    setFailure(null)
    try {
      // Lien valable quelques secondes, servi une seule fois.
      window.location.assign(await fileLink(file.id))
    } catch (error) {
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else setFailure(message(error))
    }
  }

  return (
    <main className="page">
      <p>
        <a href="/account">← Mon compte</a>
      </p>
      <h1>
        Mes justificatifs <Help section="justificatifs" />
      </h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && (
        <>
          <label className="button upload">
            {busy ? 'Envoi en cours…' : 'Ajouter un justificatif'}
            <input
              type="file"
              accept={FILE_ACCEPT}
              onChange={(event) => void upload(event)}
              disabled={busy}
              data-testid="file-input"
            />
          </label>
          <p>
            <small>
              PDF, JPG, PNG, HEIC, DOCX ou XLSX, 20 Mo au plus. Sur un téléphone, vous pouvez
              prendre la photo du justificatif.
            </small>
          </p>
          {failure && (
            <p role="alert" data-testid="file-error">
              {failure}
            </p>
          )}
          {state.files.length === 0 ? (
            <p data-testid="files-empty">Aucun justificatif pour l'instant.</p>
          ) : (
            <ul className="list" data-testid="files">
              {state.files.map((file) => (
                <li key={file.id} data-testid="file" data-kind={file.kind}>
                  <span className="file-name">{file.name}</span>
                  <small>
                    {size(file.size_bytes)} · {DATE.format(new Date(file.uploaded_at))}
                  </small>
                  <button
                    type="button"
                    className="button"
                    onClick={() => void open(file)}
                    data-testid="file-open"
                  >
                    Ouvrir
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </main>
  )
}
