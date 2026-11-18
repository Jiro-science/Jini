import { useState, type FormEvent } from 'react'

import { ApiError, verifySignature, type SignatureVerification } from '../api'
import { SIGNATURE_LABELS } from '../labels'

// Vérification publique (SPEC §6.H) : un tiers saisit le code de vérification d'un document
// signé et voit son état, ses signataires et l'empreinte du document scellé, à comparer avec le
// fichier reçu.

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })

export default function Verify() {
  const [code, setCode] = useState('')
  const [result, setResult] = useState<SignatureVerification | null>(null)
  const [failure, setFailure] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setFailure(null)
    setResult(null)
    try {
      setResult(await verifySignature(code.trim().toUpperCase()))
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.status === 404
          ? 'Aucun document ne correspond à ce code.'
          : 'Vérification impossible pour l’instant.',
      )
    }
  }

  return (
    <main className="page">
      <h1>Vérifier un document signé</h1>
      <form className="form" onSubmit={submit} data-testid="verify-form">
        <label>
          Code de vérification
          <input
            value={code}
            placeholder="XXXX-XXXX-XXXX-XXXX"
            maxLength={19}
            required
            data-testid="verify-code"
            onChange={(e) => setCode(e.target.value)}
          />
        </label>
        <button type="submit" className="button">
          Vérifier
        </button>
      </form>
      {failure && (
        <p role="alert" className="notice">
          {failure}
        </p>
      )}
      {result && (
        <section
          className={`card etat-${result.sealed ? 'ok' : 'attente'}`}
          data-testid="verify-result"
        >
          <h2>{result.title}</h2>
          <p>
            <span className={`pill ${result.sealed ? 'ok' : 'attente'}`}>
              {result.sealed
                ? 'Signé et scellé'
                : (SIGNATURE_LABELS[result.status] ?? result.status)}
            </span>
          </p>
          <ul>
            {result.signers.map((s, index) => (
              <li key={index}>
                {s.name} : {SIGNATURE_LABELS[s.status] ?? s.status}
                {s.signed_at && ` le ${DATE.format(new Date(s.signed_at))}`}
              </li>
            ))}
          </ul>
          {result.signed_document_sha256 && (
            <p>
              <small>
                Empreinte SHA-256 du document scellé : {result.signed_document_sha256}. Elle doit
                être identique à celle du fichier que vous avez reçu.
              </small>
            </p>
          )}
        </section>
      )}
    </main>
  )
}
