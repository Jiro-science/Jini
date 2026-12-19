import { useState, type FormEvent } from 'react'

import { ApiError, verifySignature, type SignatureVerification } from '../api'
import Gate from '../components/Gate'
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
    <Gate
      title="Vérifier un document signé"
      lead="Le code se trouve sur le certificat joint au document."
      wide
    >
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
        <section className="gate-body" data-testid="verify-result">
          <h2>{result.title}</h2>
          <p>
            <span className={`pill ${result.sealed ? 'ok' : 'attente'}`}>
              {result.sealed
                ? 'Signé et scellé'
                : (SIGNATURE_LABELS[result.status] ?? result.status)}
            </span>
          </p>
          <ul className="lines">
            {result.signers.map((s, index) => (
              <li key={index}>
                <span>{s.name}</span>
                {s.signed_at && <small>{DATE.format(new Date(s.signed_at))}</small>}
                <span className={`pill ${s.status === 'signed' ? 'ok' : 'attente'}`}>
                  {SIGNATURE_LABELS[s.status] ?? s.status}
                </span>
              </li>
            ))}
          </ul>
          {result.signed_document_sha256 && (
            <details>
              <summary>Comparer avec votre fichier</summary>
              <p>Votre fichier est le bon si son empreinte SHA-256 est exactement celle-ci :</p>
              <code className="digest">{result.signed_document_sha256}</code>
            </details>
          )}
        </section>
      )}
    </Gate>
  )
}
