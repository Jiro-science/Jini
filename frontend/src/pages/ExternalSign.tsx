import { useEffect, useState } from 'react'

import {
  ApiError,
  externalSignatureAction,
  fetchExternalSignature,
  type ExternalSignature,
} from '../api'
import Gate from '../components/Gate'
import { SIGNATURE_LABELS } from '../labels'
import SignRoom from '../signing/SignRoom'
import { of } from '../format'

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
      return 'Le document a changé depuis votre lecture : rechargez la page.'
    if (error.status === 429) return 'Trop de tentatives : patientez quelques minutes.'
    if (error.status === 404) return 'Lien inconnu.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export default function ExternalSign({ token }: { token: string }) {
  const [view, setView] = useState<ExternalSignature | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [codeSent, setCodeSent] = useState(false)
  const [code, setCode] = useState('')
  const [signing, setSigning] = useState(false)
  const [declining, setDeclining] = useState(false)
  const [reason, setReason] = useState('')
  const [done, setDone] = useState<string | null>(null)

  async function load() {
    try {
      setView(await fetchExternalSignature(token))
    } catch (error) {
      setFailure(message(error))
    }
  }

  useEffect(() => {
    // L'état ne change qu'à la réponse, jamais pendant l'effet ; ignorée si le lien a changé.
    let live = true
    fetchExternalSignature(token).then(
      (loaded) => live && setView(loaded),
      (error: unknown) => live && setFailure(message(error)),
    )
    return () => {
      live = false
    }
  }, [token])

  async function act(action: () => Promise<unknown>, after: () => void): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      after()
      await load()
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  const toSign = view?.my_status === 'to_sign'
  const codeInput = codeSent ? (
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
  ) : (
    <button
      type="button"
      className="button secondary"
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
  )
  return (
    <Gate title={view?.title ?? 'Signature électronique'} wide>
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
        <section className="gate-body" data-testid="external-request">
          <p>
            Demande {of(view.sender)}, adressée à {view.signer}.{' '}
            <span className="pill">{SIGNATURE_LABELS[view.my_status] ?? view.my_status}</span>
          </p>
          {view.message && <p>{view.message}</p>}
          {toSign && !declining && (
            <div className="actions">
              <button
                type="button"
                className="button"
                data-testid="external-open"
                onClick={() => setSigning(true)}
              >
                Lire et signer
              </button>
              <button type="button" className="button secondary" onClick={() => setDeclining(true)}>
                Refuser
              </button>
            </div>
          )}
          {toSign && declining && (
            <div className="form">
              {codeInput}
              <label>
                Pourquoi refusez-vous ?
                <input value={reason} onChange={(e) => setReason(e.target.value)} />
              </label>
              <div className="actions">
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setDeclining(false)}
                >
                  Retour
                </button>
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
              </div>
            </div>
          )}
          {toSign && signing && (
            <SignRoom
              title={view.title}
              source={async () => `/api/sign/${encodeURIComponent(token)}/document`}
              fields={view.fields}
              consent={view.consent}
              failure={failure}
              extra={codeInput}
              canConfirm={code.length === 6}
              declaredName={view.signer}
              onSign={(values) =>
                act(
                  () =>
                    externalSignatureAction(token, 'sign', {
                      code,
                      consent: true,
                      document_sha256: view.document_sha256,
                      values,
                    }),
                  () => {
                    setSigning(false)
                    setDone(
                      'Merci, votre signature est enregistrée. Vous recevrez une copie du document signé.',
                    )
                  },
                )
              }
              onClose={() => setSigning(false)}
            />
          )}
        </section>
      )}
    </Gate>
  )
}
