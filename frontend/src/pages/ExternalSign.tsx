import { useEffect, useState } from 'react'

import {
  ApiError,
  externalSignatureAction,
  fetchExternalSignature,
  type ExternalSignature,
} from '../api'
import { SIGNATURE_LABELS } from '../labels'
import FieldInputs from '../components/FieldInputs'
import SignaturePad, { type Strokes } from '../components/SignaturePad'
import { missing } from '../signatureFields'

// Signataire externe (SPEC §6.H), sans compte : son lien personnel ouvre cette page. Il lit le
// document, reçoit un code à usage unique par mail, consent au texte exact, puis signe ou refuse
// avec un motif. Aucune donnée n'est gardée dans le navigateur.

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'signature_code_invalid')
      return 'Code invalide ou expiré. Demandez-en un autre.'
    if (error.code === 'signature_not_your_turn')
      return 'Ce n’est pas encore votre tour, ou la demande n’est plus en cours.'
    if (error.code === 'signature_document_changed')
      return 'Le document a changé depuis votre lecture : rechargez la page.'
    if (error.status === 429) return 'Trop de tentatives : patientez quelques minutes.'
    if (error.status === 404) return 'Lien inconnu.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export default function ExternalSign({ token }: { token: string }) {
  const [view, setView] = useState<ExternalSignature | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [codeSent, setCodeSent] = useState(false)
  const [code, setCode] = useState('')
  const [agreed, setAgreed] = useState(false)
  const [values, setValues] = useState<Record<string, string>>({})
  const [strokes, setStrokes] = useState<Strokes>([])
  const [declining, setDeclining] = useState(false)
  const [reason, setReason] = useState('')
  const [done, setDone] = useState<string | null>(null)

  async function load() {
    try {
      const found = await fetchExternalSignature(token)
      setView(found)
      // Nom pré-rempli avec celui saisi par l'émetteur : la personne le confirme ou le corrige.
      setValues(
        Object.fromEntries(
          found.fields.filter((f) => f.kind === 'full_name').map((f) => [f.id, found.signer]),
        ),
      )
    } catch (error) {
      setFailure(message(error))
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])

  async function act(action: () => Promise<unknown>, after: () => void) {
    setFailure(null)
    try {
      await action()
      after()
      await load()
    } catch (error) {
      setFailure(message(error))
    }
  }

  const toSign = view?.my_status === 'to_sign'
  return (
    <main className="page">
      <h1>Signature électronique</h1>
      {failure && (
        <p role="alert" className="notice" data-testid="external-error">
          {failure}
        </p>
      )}
      {done && (
        <p className="notice" data-testid="external-done">
          {done}
        </p>
      )}
      {view && (
        <section className="card" data-testid="external-request">
          <h2>{view.title}</h2>
          <p>
            Demande de {view.sender}, adressée à {view.signer}.{' '}
            <span className="pill">{SIGNATURE_LABELS[view.my_status] ?? view.my_status}</span>
          </p>
          {view.message && <p>{view.message}</p>}
          <p>
            <a
              className="button secondary"
              href={`/api/sign/${encodeURIComponent(token)}/document`}
              target="_blank"
              rel="noopener noreferrer"
            >
              Lire le document
            </a>
          </p>
          <p>
            <small>Empreinte du document : {view.document_sha256}</small>
          </p>
          {toSign && !codeSent && (
            <button
              type="button"
              className="button"
              data-testid="external-code"
              onClick={() =>
                void act(
                  () => externalSignatureAction(token, 'code'),
                  () => setCodeSent(true),
                )
              }
            >
              Recevoir mon code par mail
            </button>
          )}
          {toSign && codeSent && (
            <div className="form">
              <label>
                Code reçu par mail
                <input
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={code}
                  data-testid="external-code-input"
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
                />
              </label>
              {!declining ? (
                <>
                  <FieldInputs
                    fields={view.fields}
                    values={values}
                    onChange={setValues}
                    declaredName
                  />
                  <SignaturePad onChange={setStrokes} />
                  <p>{view.consent}</p>
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={agreed}
                      data-testid="external-agree"
                      onChange={(e) => setAgreed(e.target.checked)}
                    />{' '}
                    J’ai lu le document et je le signe.
                  </label>
                  <div className="actions">
                    <button
                      type="button"
                      className="button"
                      disabled={!agreed || code.length !== 6 || missing(view.fields, values, true)}
                      data-testid="external-sign"
                      onClick={() =>
                        void act(
                          () =>
                            externalSignatureAction(token, 'sign', {
                              code,
                              consent: true,
                              document_sha256: view.document_sha256,
                              values,
                              drawing: strokes.length ? strokes : null,
                            }),
                          () =>
                            setDone(
                              'Merci, votre signature est enregistrée. Vous recevrez une copie du document signé.',
                            ),
                        )
                      }
                    >
                      Signer définitivement
                    </button>
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => setDeclining(true)}
                    >
                      Refuser
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <label>
                    Pourquoi refusez-vous ?
                    <input value={reason} onChange={(e) => setReason(e.target.value)} />
                  </label>
                  <div className="actions">
                    <button
                      type="button"
                      className="button"
                      disabled={reason.trim().length < 3 || code.length !== 6}
                      onClick={() =>
                        void act(
                          () => externalSignatureAction(token, 'decline', { code, reason }),
                          () => setDone('Votre refus est enregistré.'),
                        )
                      }
                    >
                      Confirmer le refus
                    </button>
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => setDeclining(false)}
                    >
                      Retour
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </section>
      )}
    </main>
  )
}
