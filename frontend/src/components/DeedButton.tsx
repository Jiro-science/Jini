import { useEffect, useRef, useState } from 'react'

import { ApiError, createFromRegister, type StoredFile } from '../api'
import DocumentReady from './DocumentReady'

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'conversion_unavailable' || error.code === 'conversion_failed')
      return 'La mise en PDF ne répond pas. Réessayez dans un instant.'
    if (error.reason) return error.reason
  }
  return "L'acte n'a pas pu être créé. Réessayez dans un instant."
}

/** Crée l'acte d'une inscription au registre (cession, décision), rempli par Jini. */
export default function DeedButton({
  code,
  sourceId,
  label,
  signers,
  auto = false,
}: {
  code: string
  sourceId: string
  label: string
  signers?: string[]
  // Crée l'acte tout de suite ; le bouton ne sert plus qu'à réessayer.
  auto?: boolean
}) {
  const [made, setMade] = useState<StoredFile | null>(null)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  async function create() {
    setBusy(true)
    setFailure(null)
    try {
      setMade(await createFromRegister(code, sourceId))
    } catch (error) {
      setFailure(message(error))
    } finally {
      setBusy(false)
    }
  }

  const started = useRef(false)
  useEffect(() => {
    if (!auto || started.current) return
    started.current = true
    void create()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auto])

  if (made)
    return (
      <DocumentReady
        file={made}
        title={made.name.replace(/\.pdf$/, '')}
        signers={signers}
        testId="deed-ready"
        onFailure={(error) => setFailure(message(error))}
      />
    )
  return (
    <>
      <button
        type="button"
        className="button secondary"
        disabled={busy}
        onClick={() => void create()}
        data-testid="deed-create"
      >
        {busy ? 'Création du PDF…' : label}
      </button>
      {failure && <p role="alert">{failure}</p>}
    </>
  )
}
