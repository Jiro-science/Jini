import { useEffect, useState } from 'react'

import {
  ApiError,
  fetchDirectory,
  fetchSignatures,
  NotSignedInError,
  sendSignatureRequest,
  signatureAction,
  type Person,
  type SignatureList,
  type SignatureRequestItem,
} from '../api'
import Icon from '../components/Icon'
import ReasonForm from '../components/ReasonForm'
import { RecordRow, RecordSheet } from '../components/Records'
import { formatDay } from '../format'
import { useReadyDocument } from '../readyDocument'
import SendRoom from '../signing/SendRoom'
import SignRoom from '../signing/SignRoom'
import Help from '../components/Help'
import { SIGNATURE_LABELS } from '../labels'
import PageHeader from '../components/PageHeader'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import { say } from '../toast'
import Waiting from '../components/Waiting'

// Signature électronique (SPEC §6.H) : à signer, envoyées, et l'envoi d'un PDF à signer.
// Signer exige une connexion récente (passkey) et le consentement au texte exact ; chaque étape
// est tracée, la signature ancrée ; à la fin, le document et le certificat sont scellés et
// envoyés à chacun.

const TONE: Record<string, string> = {
  completed: 'ok',
  in_progress: 'attente',
  declined: 'ko',
  cancelled: 'ko',
  expired: 'ko',
}
const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.code === 'partner_signature_refused')
      return 'Seul le référent envoie un partenariat en discussion à la signature.'
    if (error.code === 'partner_not_found') return 'Ce partenaire est introuvable.'
    if (error.code === 'signature_document_changed')
      return 'Le document a changé depuis votre lecture : rechargez la page.'
    if (error.code === 'signature_setup_invalid')
      return `${error.reason ?? 'Vérifiez les signataires et la date limite'}. Revenez à l’étape « Signataires ».`
    if (error.code === 'signature_pdf_required' || error.code === 'signature_pdf_unreadable')
      return 'Seul un PDF lisible peut être signé.'
    if (error.code === 'signature_field_invalid')
      return 'Vérifiez les champs : un nom pour chacun, et une place sur la page.'
    if (error.code === 'signature_values_invalid') return 'Un champ est vide ou mal rempli.'
    if (error.code === 'signer_invalid') return 'Un signataire externe a une adresse et un nom.'
    if (error.status === 422) return 'Vérifiez les champs, et un motif d’au moins 3 caractères.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; list: SignatureList; people: Person[] }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function Signatures() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [signing, setSigning] = useState(false)
  const ready = useReadyDocument()
  // Partenariat à signer (§6.I) : la fiche passe à « signé » à la fin du scellement.
  const [partner] = useState(() => new URLSearchParams(window.location.search).get('partenaire'))
  const [sending, setSending] = useState(ready !== null || partner !== null)

  async function load(signal?: AbortSignal): Promise<State> {
    const [list, people] = await Promise.all([
      fetchSignatures(signal),
      fetchDirectory(signal).catch(() => []),
    ])
    return { type: 'ready', list, people }
  }

  useEffect(() => {
    const controller = new AbortController()
    show(
      () =>
        Promise.all([
          fetchSignatures(controller.signal),
          fetchDirectory(controller.signal).catch(() => []),
        ]),
      ([list, people]) => setState({ type: 'ready', list, people }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
    })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      setState(await load())
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  async function open(id: string, kind: 'document' | 'result') {
    setFailure(null)
    try {
      const body = (await signatureAction(id, kind)) as Record<string, string>
      const url = kind === 'document' ? body.url : body.document_url
      if (url) window.open(url, '_blank', 'noopener')
    } catch (error) {
      setFailure(message(error))
    }
  }

  const opened =
    state.type === 'ready'
      ? [...state.list.to_sign, ...state.list.sent].find((item) => item.id === openId)
      : undefined
  // Déjà signés, terminés, ou en attente du tour d'un autre.
  const followed = state.type === 'ready' ? state.list.to_sign.filter((item) => !item.can_sign) : []

  return (
    <main className="page">
      <PageHeader
        title="Signatures"
        help={<Help section="signatures" />}
        lead="Chaque signature est tracée ; chacun reçoit sa copie."
        action={
          state.type === 'ready' &&
          state.list.can_send && (
            <button
              type="button"
              className="button"
              data-testid="signature-new"
              onClick={() => setSending(true)}
            >
              <Icon name="plus" />
              Faire signer un document
            </button>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="signature-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <List
            title="À signer"
            empty="Rien à signer."
            testId="to-sign"
            items={state.list.to_sign.filter((item) => item.can_sign)}
            onOpen={setOpenId}
            onSign={(id) => {
              setOpenId(id)
              setSigning(true)
            }}
          />
          {followed.length > 0 && (
            <List
              title="Mes autres documents"
              empty=""
              testId="followed"
              items={followed}
              onOpen={setOpenId}
            />
          )}
          {state.list.can_send && (
            <List
              title="Envoyées"
              empty="Aucune demande envoyée."
              testId="sent"
              items={state.list.sent}
              onOpen={setOpenId}
            />
          )}
          {opened && !signing && (
            <Sheet
              key={opened.id}
              item={opened}
              run={run}
              open={open}
              failure={failure}
              onSign={() => setSigning(true)}
              onClose={() => setOpenId(null)}
            />
          )}
          {opened && signing && (
            <SignRoom
              title={opened.title}
              source={async () => {
                const body = (await signatureAction(opened.id, 'document')) as { url: string }
                return body.url
              }}
              fields={opened.my_fields}
              consent={opened.consent}
              failure={failure}
              onSign={async (values) => {
                const ok = await run(() =>
                  signatureAction(opened.id, 'sign', {
                    consent: true,
                    document_sha256: opened.document_sha256,
                    values,
                  }),
                )
                if (ok) {
                  setSigning(false)
                  say('Votre signature est bien enregistrée.')
                }
                return ok
              }}
              onClose={() => {
                setSigning(false)
                setOpenId(null)
              }}
            />
          )}
          {sending && partner && (
            <p className="notice info" data-testid="signature-partner">
              Cette demande est liée au partenaire : sa fiche passera à « Signé » une fois le
              document signé par tous, et le contrat sera rangé dans les documents.
            </p>
          )}
          {sending && (
            <SendRoom
              ready={ready}
              people={state.people}
              failure={failure}
              onSend={async (body) => {
                const ok = await run(() =>
                  sendSignatureRequest(partner ? { ...body, partner_id: partner } : body),
                )
                if (ok) {
                  setSending(false)
                  say('Le document est envoyé. Chaque signataire est prévenu.')
                }
                return ok
              }}
              onClose={() => setSending(false)}
            />
          )}
        </>
      )}
    </main>
  )
}

function List({
  title,
  empty,
  testId,
  items,
  onOpen,
  onSign,
}: {
  title: string
  empty: string
  testId: string
  items: SignatureRequestItem[]
  onOpen: (id: string) => void
  onSign?: (id: string) => void
}) {
  return (
    <section className="panel">
      <h2>{title}</h2>
      {items.length === 0 && <p>{empty}</p>}
      <ul className="records" data-testid={testId}>
        {items.map((item) => {
          const signed = item.signers.filter((s) => s.status === 'signed').length
          return (
            <RecordRow
              key={item.id}
              testId="signature"
              title={item.title}
              note={`De ${item.sender}`}
              extra={
                <span className="signed-count" data-testid="signature-count">
                  {signed} signature{signed > 1 ? 's' : ''} sur {item.signers.length}
                  <i aria-hidden="true">
                    <b style={{ width: `${(signed / Math.max(item.signers.length, 1)) * 100}%` }} />
                  </i>
                </span>
              }
              dateLabel={item.status === 'in_progress' ? 'À signer avant le' : 'Date limite'}
              date={formatDay(item.expires_at.slice(0, 10))}
              status={
                item.can_sign
                  ? { label: 'À signer', tone: 'attente', testId: 'signature-status' }
                  : {
                      label: SIGNATURE_LABELS[item.status] ?? item.status,
                      tone: TONE[item.status],
                      testId: 'signature-status',
                    }
              }
              action={
                onSign &&
                item.can_sign && (
                  <button
                    type="button"
                    className="button"
                    aria-label={`Lire et signer : ${item.title}`}
                    onClick={() => onSign(item.id)}
                    data-testid="signature-read"
                  >
                    Lire et signer
                  </button>
                )
              }
              onOpen={() => onOpen(item.id)}
            />
          )
        })}
      </ul>
    </section>
  )
}

function Sheet({
  item,
  run,
  open,
  failure,
  onSign,
  onClose,
}: {
  item: SignatureRequestItem
  run: (action: () => Promise<unknown>) => Promise<boolean>
  open: (id: string, kind: 'document' | 'result') => void
  failure: string | null
  onSign: () => void
  onClose: () => void
}) {
  const [mode, setMode] = useState<'decline' | 'cancel' | null>(null)
  // Le document s'ouvre avec les signatures déjà posées (ADR-0067).
  const begun = item.status === 'in_progress' && item.signers.some((s) => s.status === 'signed')
  // Signé par la personne, pas encore par tous : le document final n'existe pas.
  const waiting = item.my_status === 'signed' && item.status === 'in_progress'
  const missing = item.signers.filter((s) => s.status !== 'signed').map((s) => s.name)
  return (
    <RecordSheet
      testId="signature-sheet"
      title={item.title}
      status={{ label: SIGNATURE_LABELS[item.status] ?? item.status, tone: TONE[item.status] }}
      failure={failure}
      onClose={onClose}
      facts={[
        ['Demandé par', item.sender],
        ['Message', item.message],
        ['À signer avant', formatDay(item.expires_at.slice(0, 10))],
        ['Ordre', item.signers.length > 1 && (item.sequential ? 'Chacun son tour' : 'Libre')],
        ['Code de contrôle', item.verification_code],
      ]}
      actions={
        mode ? (
          <ReasonForm
            label="Pourquoi"
            name="reason"
            submit={mode === 'decline' ? 'Refuser de signer' : 'Annuler la demande'}
            testId="signature-reason-submit"
            onBack={() => setMode(null)}
            onSubmit={(reason) => run(() => signatureAction(item.id, mode, { reason }))}
          />
        ) : (
          <>
            {item.can_sign && (
              <button
                type="button"
                className="button"
                data-testid="signature-sign"
                onClick={onSign}
              >
                Lire et signer
              </button>
            )}
            {item.sealed && (
              <button type="button" className="button" onClick={() => open(item.id, 'result')}>
                Ouvrir le document signé
              </button>
            )}
            {!item.can_sign && !item.sealed && (
              <button
                type="button"
                className="button secondary"
                onClick={() => open(item.id, 'document')}
              >
                {begun ? 'Voir les signatures déjà posées' : 'Lire le document'}
              </button>
            )}
            {item.can_sign && (
              <button type="button" className="button secondary" onClick={() => setMode('decline')}>
                Refuser
              </button>
            )}
            {item.can_cancel && (
              <button type="button" className="button secondary" onClick={() => setMode('cancel')}>
                Annuler la demande
              </button>
            )}
          </>
        )
      }
    >
      {waiting && (
        <p className="notice info" data-testid="signature-waiting">
          Votre signature est sur le document. Il sera complet quand {missing.join(' et ')}{' '}
          {missing.length > 1 ? 'auront' : 'aura'} signé.
        </p>
      )}
      <h3>Signataires</h3>
      <ul className="steps">
        {item.signers.map((s, index) => (
          <li key={index}>
            <span>
              {s.name}
              <small>
                {s.external && 'Personne extérieure. '}
                {s.signed_at && `Signé le ${DATE.format(new Date(s.signed_at))}`}
              </small>
            </span>
            <span className={`pill ${s.status === 'signed' ? 'ok' : ''}`}>
              {SIGNATURE_LABELS[s.status] ?? s.status}
            </span>
          </li>
        ))}
      </ul>
    </RecordSheet>
  )
}
