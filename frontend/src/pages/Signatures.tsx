import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react'

import {
  ApiError,
  fetchCapital,
  fetchDecisions,
  fetchDirectory,
  fetchTemplates,
  generateDocument,
  fetchSignatures,
  NotSignedInError,
  sendSignatureRequest,
  signatureAction,
  uploadFile,
  type DocumentTemplate,
  type Person,
  type SignatureList,
  type SignatureRequestItem,
} from '../api'
import FieldInputs from '../components/FieldInputs'
import type { Placement, PlaceItem } from '../components/PdfPlacer'
import SignaturePad, { type Strokes } from '../components/SignaturePad'
import { missing } from '../signatureFields'
import Help from '../components/Help'
import { SIGNATURE_LABELS } from '../labels'

// Aperçu du PDF (pdf.js, lourd) : chargé seulement quand on ouvre le placement.
const PdfPlacer = lazy(() => import('../components/PdfPlacer'))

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
const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return 'Signer est une action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'signature_document_changed')
      return 'Le document a changé depuis votre lecture : rechargez la page.'
    if (error.code === 'signature_setup_invalid')
      return 'Vérifiez les signataires (chacun une fois) et l’échéance.'
    if (error.code === 'signature_pdf_required' || error.code === 'signature_pdf_unreadable')
      return 'Seul un PDF lisible peut être signé.'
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

  async function load(signal?: AbortSignal): Promise<State> {
    const [list, people] = await Promise.all([
      fetchSignatures(signal),
      fetchDirectory(signal).catch(() => []),
    ])
    return { type: 'ready', list, people }
  }

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([
      fetchSignatures(controller.signal),
      fetchDirectory(controller.signal).catch(() => []),
    ])
      .then(([list, people]) => setState({ type: 'ready', list, people }))
      .catch((error: unknown) => {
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

  return (
    <main className="page">
      <h1>
        Signatures <Help section="signatures" />
      </h1>
      <p className="subtitle">
        Chaque signature est tracée et scellée ; une copie du document signé part à chacun.
      </p>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="signature-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <h2>À signer</h2>
          {state.list.to_sign.length === 0 && <p>Rien à signer.</p>}
          <ul className="list" data-testid="to-sign">
            {state.list.to_sign.map((item) => (
              <Item key={`s-${item.id}`} item={item} run={run} open={open} />
            ))}
          </ul>
          {state.list.can_send && (
            <>
              <h2>Envoyées</h2>
              {state.list.sent.length === 0 && <p>Aucune demande envoyée.</p>}
              <ul className="list" data-testid="sent">
                {state.list.sent.map((item) => (
                  <Item key={`e-${item.id}`} item={item} run={run} open={open} />
                ))}
              </ul>
              <SendForm
                people={state.people}
                onSubmit={(body) => run(() => sendSignatureRequest(body))}
                onError={(error) => setFailure(message(error))}
              />
            </>
          )}
        </>
      )}
    </main>
  )
}

function Item({
  item,
  run,
  open,
}: {
  item: SignatureRequestItem
  run: (action: () => Promise<unknown>) => Promise<boolean>
  open: (id: string, kind: 'document' | 'result') => void
}) {
  const [mode, setMode] = useState<'sign' | 'decline' | 'cancel' | null>(null)
  const [agreed, setAgreed] = useState(false)
  const [values, setValues] = useState<Record<string, string>>({})
  const [strokes, setStrokes] = useState<Strokes>([])
  const [reason, setReason] = useState('')
  const signed = item.signers.filter((s) => s.status === 'signed').length
  return (
    <li data-testid="signature" className={`etat-${TONE[item.status] ?? 'attente'}`}>
      <div>
        <strong>{item.title}</strong>{' '}
        <span className={`pill ${TONE[item.status] ?? ''}`} data-testid="signature-status">
          {SIGNATURE_LABELS[item.status] ?? item.status}
        </span>{' '}
        {item.sealed && <span className="pill ok">Scellé</span>}
        <br />
        <small>
          De {item.sender} · {signed} sur {item.signers.length} signature(s) · échéance le{' '}
          {DATE.format(new Date(item.expires_at))}
          {item.sequential ? ' · chacun son tour' : ' · en parallèle'}
          {item.verification_code && ` · code de vérification ${item.verification_code}`}
        </small>
        <ol className="signers">
          {item.signers.map((s, index) => (
            <li key={index}>
              {s.name}
              {s.external && ' (externe)'} : {SIGNATURE_LABELS[s.status] ?? s.status}
              {s.signed_at && ` le ${DATE.format(new Date(s.signed_at))}`}
            </li>
          ))}
        </ol>
      </div>
      <div className="actions">
        <button
          type="button"
          className="button secondary"
          onClick={() => open(item.id, 'document')}
        >
          Lire le document
        </button>
        {item.sealed && (
          <button type="button" className="button" onClick={() => open(item.id, 'result')}>
            Document signé
          </button>
        )}
        {item.can_sign && mode === null && (
          <>
            <button
              type="button"
              className="button"
              data-testid="signature-sign"
              onClick={() => setMode('sign')}
            >
              Signer
            </button>
            <button type="button" className="button secondary" onClick={() => setMode('decline')}>
              Refuser
            </button>
          </>
        )}
        {item.can_cancel && mode === null && (
          <button type="button" className="button secondary" onClick={() => setMode('cancel')}>
            Annuler la demande
          </button>
        )}
      </div>
      {mode === 'sign' && (
        <div className="form" data-testid="signature-consent">
          <FieldInputs fields={item.my_fields} values={values} onChange={setValues} />
          <SignaturePad onChange={setStrokes} />
          <p>{item.consent}</p>
          <label className="check">
            <input
              type="checkbox"
              checked={agreed}
              data-testid="signature-agree"
              onChange={(e) => setAgreed(e.target.checked)}
            />{' '}
            J’ai lu le document et je le signe.
          </label>
          <div className="actions">
            <button
              type="button"
              className="button"
              disabled={!agreed || missing(item.my_fields, values)}
              data-testid="signature-confirm"
              onClick={() =>
                void run(() =>
                  signatureAction(item.id, 'sign', {
                    consent: true,
                    document_sha256: item.document_sha256,
                    values,
                    drawing: strokes.length ? strokes : null,
                  }),
                ).then((ok) => ok && setMode(null))
              }
            >
              Signer définitivement
            </button>
            <button type="button" className="button secondary" onClick={() => setMode(null)}>
              Annuler
            </button>
          </div>
        </div>
      )}
      {(mode === 'decline' || mode === 'cancel') && (
        <div className="form">
          <label>
            Pourquoi
            <input value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} />
          </label>
          <div className="actions">
            <button
              type="button"
              className="button"
              onClick={() =>
                void run(() => signatureAction(item.id, mode, { reason })).then(
                  (ok) => ok && setMode(null),
                )
              }
            >
              {mode === 'decline' ? 'Refuser de signer' : 'Annuler la demande'}
            </button>
            <button type="button" className="button secondary" onClick={() => setMode(null)}>
              Retour
            </button>
          </div>
        </div>
      )}
    </li>
  )
}

// Champs à remplir (porteur, 18/11/2026) : pour l'émetteur lui-même (rempli maintenant, écrit
// dans le document avant toute signature), pour un signataire, ou pour tous. Les champs
// automatiques (nom, mail, date) sont écrits par Jini, sans saisie.
type Owner = 'me' | 'all' | number
type FieldDraft = {
  id: number
  owner: Owner
  label: string
  kind: string
  required: boolean
  expected: string
  value: string
}
type SignerDraft = {
  id: number
  kind: 'internal' | 'external'
  user_id: string
  email: string
  name: string
}
const EMPTY_SIGNER: Omit<SignerDraft, 'id'> = {
  kind: 'internal',
  user_id: '',
  email: '',
  name: '',
}
const DEFAULT_LABELS: Record<string, string> = {
  full_name: 'Nom et prénom',
  email: 'Adresse mail',
  signing_date: 'Date',
  address: 'Adresse',
  number: 'Nombre',
  amount: 'Montant',
  phone: 'Téléphone',
  id_number: 'N° de pièce d’identité',
  date: 'Date',
  mention: 'Mention',
}
const FIELD_KINDS: Record<string, string> = {
  full_name: 'Nom et prénom (pré-rempli)',
  email: 'Adresse mail (pré-remplie)',
  signing_date: 'Date du jour (automatique)',
  text: 'Texte libre',
  address: 'Adresse',
  amount: 'Montant en FCFA (chiffres et lettres)',
  number: 'Nombre',
  phone: 'Téléphone',
  id_number: 'Numéro (pièce, contrat…)',
  date: 'Date à saisir',
  checkbox: 'Case à cocher',
  mention: 'Mention à recopier',
}
// Ajouts en un geste : les champs les plus courants, déjà réglés.
const QUICK_FIELDS: { text: string; kind: string; expected?: string }[] = [
  { text: 'Nom', kind: 'full_name' },
  { text: 'Date', kind: 'signing_date' },
  { text: 'Adresse', kind: 'address' },
  { text: 'Montant', kind: 'amount' },
  { text: 'Téléphone', kind: 'phone' },
  { text: '« Lu et approuvé »', kind: 'mention', expected: 'Lu et approuvé' },
]
const AUTOMATIC = ['full_name', 'email', 'signing_date']
const MAX_FIELDS = 10

function SendForm({
  people,
  onSubmit,
  onError,
}: {
  people: Person[]
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
  onError: (error: unknown) => void
}) {
  const [busy, setBusy] = useState(false)
  const ids = useRef(1)
  const [signers, setSigners] = useState<SignerDraft[]>([{ ...EMPTY_SIGNER, id: 0 }])
  const [fields, setFields] = useState<FieldDraft[]>([])
  const [sequential, setSequential] = useState(true)
  // Document déposé, ou rempli par Jini depuis un modèle.
  const [mode, setMode] = useState<'upload' | 'template'>('upload')
  const [file, setFile] = useState<File | null>(null)
  const [placements, setPlacements] = useState<Record<string, Placement>>({})
  const [templates, setTemplates] = useState<DocumentTemplate[]>([])
  const [templateKey, setTemplateKey] = useState('')
  const [sourceId, setSourceId] = useState('')
  const [decisions, setDecisions] = useState<{ id: string; label: string }[]>([])
  const [transfers, setTransfers] = useState<{ id: string; label: string }[]>([])
  const chosen = templates.find((t) => t.key === templateKey)
  useEffect(() => {
    if (mode !== 'template' || templates.length) return
    const controller = new AbortController()
    Promise.all([
      fetchTemplates(controller.signal),
      fetchDecisions(controller.signal).catch(() => []),
      fetchCapital(controller.signal).catch(() => null),
    ])
      .then(([found, list, capital]) => {
        setTemplates(found)
        setDecisions(list.map((d) => ({ id: d.id, label: `${d.title} (${d.decided_on})` })))
        setTransfers(
          (capital?.movements ?? [])
            .filter((m) => m.type === 'share_transfer')
            .map((m) => ({ id: m.id, label: `Cession de ${m.shares} actions, ${m.occurred_on}` })),
        )
      })
      .catch(() => undefined)
    return () => controller.abort()
  }, [mode, templates.length])
  // Échéance proposée : dans deux semaines (calculée une fois).
  const [inTwoWeeks] = useState(() =>
    new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10),
  )

  const signerName = (s: SignerDraft, index: number) => {
    if (s.kind === 'external') return s.name.trim() || `Signataire ${index + 1}`
    const person = people.find((p) => p.user_id === s.user_id)
    return person ? `${person.given_name} ${person.family_name}` : `Signataire ${index + 1}`
  }
  const filled = fields.filter((f) => f.label.trim())
  const forSigner = (signer: SignerDraft) =>
    filled.filter((f) => f.owner === 'all' || f.owner === signer.id)
  const where = (key: string) => (mode === 'upload' ? (placements[key] ?? null) : null)

  // Éléments à placer : la signature de chacun, puis chaque champ, pour chacun de ses titulaires.
  const placeItems: PlaceItem[] = [
    ...signers.map((s, index) => ({
      key: `s${s.id}`,
      label: `Signature de ${signerName(s, index)}`,
      signature: true,
      tone: index + 1,
    })),
    ...filled
      .filter((f) => f.owner === 'me')
      .map((f) => ({
        key: `f${f.id}:me`,
        label: `${f.label} (vous)`,
        signature: false,
        tone: 0,
      })),
    ...signers.flatMap((s, index) =>
      forSigner(s).map((f) => ({
        key: `f${f.id}:${s.id}`,
        label: `${f.label} (${signerName(s, index)})`,
        signature: false,
        tone: index + 1,
      })),
    ),
  ]

  function changeSigner(id: number, patch: Partial<SignerDraft>) {
    setSigners(signers.map((s) => (s.id === id ? { ...s, ...patch } : s)))
  }

  function changeField(id: number, patch: Partial<FieldDraft>) {
    setFields(fields.map((f) => (f.id === id ? { ...f, ...patch } : f)))
  }

  function addField(kind: string, expected = '') {
    if (fields.length >= MAX_FIELDS) return
    // Par défaut, le champ est pour tous les signataires (ou le seul).
    const id = ids.current++
    setFields([
      ...fields,
      {
        id,
        owner: 'all',
        label: DEFAULT_LABELS[kind] ?? '',
        kind,
        required: true,
        expected,
        value: '',
      },
    ])
  }

  function removeSigner(id: number) {
    setSigners(signers.filter((s) => s.id !== id))
    // Ses champs à lui passent à « tous », plutôt que de disparaître sans prévenir.
    setFields(fields.map((f) => (f.owner === id ? { ...f, owner: 'all' } : f)))
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const upload = data.get('file')
    if (mode === 'upload' && (!(upload instanceof File) || upload.size === 0)) return
    if (mode === 'template' && !(templateKey && sourceId)) return
    setBusy(true)
    try {
      // Document déposé, ou rempli par Jini depuis un modèle (calculs automatiques).
      const stored =
        mode === 'template'
          ? { id: (await generateDocument(templateKey, sourceId)).file_id }
          : await uploadFile(upload as File)
      const fieldsFor = (s: SignerDraft) =>
        forSigner(s).map((f) => ({
          label: f.label.trim(),
          kind: f.kind,
          required: f.required,
          expected: f.kind === 'mention' ? f.expected.trim() : null,
          placement: where(`f${f.id}:${s.id}`),
        }))
      const done = await onSubmit({
        title: String(data.get('title') ?? ''),
        message: data.get('message') || null,
        file_id: stored.id,
        sequential,
        expires_at: new Date(`${String(data.get('expires_on'))}T23:59:00`).toISOString(),
        signers: signers.map((s) => ({
          ...(s.kind === 'internal'
            ? { user_id: s.user_id }
            : { email: s.email.trim(), name: s.name.trim() }),
          fields: fieldsFor(s),
          signature_box: where(`s${s.id}`),
        })),
        sender_fields: filled
          .filter((f) => f.owner === 'me')
          .map((f) => ({
            label: f.label.trim(),
            kind: f.kind,
            value: AUTOMATIC.includes(f.kind) ? '' : f.value,
            expected: f.kind === 'mention' ? f.expected.trim() : null,
            placement: where(`f${f.id}:me`),
          })),
      })
      if (done) {
        form.reset()
        setSigners([{ ...EMPTY_SIGNER, id: ids.current++ }])
        setFields([])
        setPlacements({})
        setFile(null)
      }
    } catch (error) {
      onError(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card form" data-testid="signature-send" onSubmit={(e) => void submit(e)}>
      <h2>Envoyer un document à signer</h2>
      <label>
        Intitulé
        <input name="title" required minLength={2} maxLength={160} />
      </label>
      <label>
        Message aux signataires (facultatif)
        <input name="message" maxLength={2000} />
      </label>
      <fieldset className="card">
        <legend>Document</legend>
        <label className="check">
          <input
            type="radio"
            name="mode"
            checked={mode === 'upload'}
            onChange={() => setMode('upload')}
          />{' '}
          Déposer un PDF
        </label>
        <label className="check">
          <input
            type="radio"
            name="mode"
            checked={mode === 'template'}
            data-testid="signature-mode-template"
            onChange={() => setMode('template')}
          />{' '}
          Faire remplir un modèle par Jini
        </label>
        {mode === 'upload' ? (
          <input
            type="file"
            name="file"
            accept="application/pdf"
            required
            data-testid="signature-file"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null)
              setPlacements({})
            }}
          />
        ) : (
          <>
            <select
              value={templateKey}
              data-testid="signature-template"
              onChange={(e) => {
                setTemplateKey(e.target.value)
                setSourceId('')
              }}
            >
              <option value="">Choisir un modèle…</option>
              {templates.map((t) => (
                <option key={t.key} value={t.key}>
                  {t.title}
                  {t.validated ? '' : ' (provisoire)'}
                </option>
              ))}
            </select>
            {templateKey && (
              <select
                value={sourceId}
                data-testid="signature-source"
                onChange={(e) => setSourceId(e.target.value)}
              >
                <option value="">
                  {chosen?.source === 'decision' ? 'Choisir la décision…' : 'Choisir la cession…'}
                </option>
                {(chosen?.source === 'decision' ? decisions : transfers).map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.label}
                  </option>
                ))}
              </select>
            )}
            {chosen && !chosen.validated && (
              <small>Modèle non validé : le document portera « PROVISOIRE, à valider ».</small>
            )}
          </>
        )}
      </fieldset>
      <fieldset className="card">
        <legend>Signataires</legend>
        {signers.map((s, index) => (
          <div key={s.id} className="actions" data-testid="signature-signer">
            <span>{index + 1}.</span>
            <select
              value={s.kind}
              onChange={(e) => changeSigner(s.id, { kind: e.target.value as SignerDraft['kind'] })}
            >
              <option value="internal">Personne de Jini</option>
              <option value="external">Personne extérieure</option>
            </select>
            {s.kind === 'internal' ? (
              <select
                value={s.user_id}
                required
                data-testid="signature-person"
                onChange={(e) => changeSigner(s.id, { user_id: e.target.value })}
              >
                <option value="">Choisir…</option>
                {people.map((p) => (
                  <option key={p.user_id} value={p.user_id}>
                    {p.given_name} {p.family_name}
                  </option>
                ))}
              </select>
            ) : (
              <>
                <input
                  placeholder="Nom"
                  value={s.name}
                  required
                  onChange={(e) => changeSigner(s.id, { name: e.target.value })}
                />
                <input
                  type="email"
                  placeholder="Adresse mail"
                  value={s.email}
                  required
                  onChange={(e) => changeSigner(s.id, { email: e.target.value })}
                />
              </>
            )}
            {signers.length > 1 && (
              <button type="button" onClick={() => removeSigner(s.id)}>
                Retirer
              </button>
            )}
          </div>
        ))}
        {signers.length < 20 && (
          <button
            type="button"
            data-testid="signature-add-signer"
            onClick={() => setSigners([...signers, { ...EMPTY_SIGNER, id: ids.current++ }])}
          >
            Ajouter un signataire
          </button>
        )}
        <label className="check">
          <input
            type="checkbox"
            checked={sequential}
            onChange={(e) => setSequential(e.target.checked)}
          />{' '}
          Chacun son tour, dans cet ordre
        </label>
      </fieldset>
      <fieldset className="card" data-testid="signature-fields-editor">
        <legend>Champs à remplir (facultatif)</legend>
        <small>
          La date est écrite par Jini. Le nom et le mail viennent du compte Jini ; pour une personne
          extérieure, de ce que vous avez saisi : elle confirme ou corrige son nom en signant, et
          son adresse est prouvée par le code reçu. Un champ « pour moi » se remplit maintenant et
          figure dans le document avant toute signature.
        </small>
        {fields.map((f) => {
          const automatic = AUTOMATIC.includes(f.kind)
          return (
            <div key={f.id} className="actions" data-testid="signature-field">
              <select
                aria-label="Pour qui"
                value={String(f.owner)}
                data-testid="signature-field-owner"
                onChange={(e) => {
                  const v = e.target.value
                  changeField(f.id, { owner: v === 'me' || v === 'all' ? v : Number(v) })
                }}
              >
                <option value="all">
                  {signers.length > 1 ? 'Pour tous les signataires' : 'Pour le signataire'}
                </option>
                {signers.length > 1 &&
                  signers.map((s, index) => (
                    <option key={s.id} value={s.id}>
                      Pour {signerName(s, index)}
                    </option>
                  ))}
                <option value="me">Pour moi (émetteur)</option>
              </select>
              <select
                aria-label="Type"
                value={f.kind}
                data-testid="signature-field-kind"
                onChange={(e) => {
                  // Intitulé proposé selon le type, sans écraser un intitulé personnalisé.
                  const kind = e.target.value
                  const generic = !f.label.trim() || Object.values(DEFAULT_LABELS).includes(f.label)
                  changeField(
                    f.id,
                    generic ? { kind, label: DEFAULT_LABELS[kind] ?? '' } : { kind },
                  )
                }}
              >
                {Object.entries(FIELD_KINDS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
              <input
                aria-label="Intitulé"
                placeholder="Intitulé du champ"
                value={f.label}
                maxLength={80}
                data-testid="signature-field-label"
                onChange={(e) => changeField(f.id, { label: e.target.value })}
              />
              {f.kind === 'mention' && (
                <input
                  placeholder="Texte exact (ex. Lu et approuvé)"
                  value={f.expected}
                  maxLength={120}
                  onChange={(e) => changeField(f.id, { expected: e.target.value })}
                />
              )}
              {f.owner === 'me' && !automatic && f.kind !== 'mention' && (
                <input
                  aria-label="Valeur"
                  placeholder="Votre valeur"
                  type={f.kind === 'date' ? 'date' : f.kind === 'phone' ? 'tel' : 'text'}
                  inputMode={
                    f.kind === 'amount' ? 'numeric' : f.kind === 'number' ? 'decimal' : undefined
                  }
                  value={f.value}
                  maxLength={200}
                  required
                  data-testid="signature-field-value"
                  onChange={(e) => changeField(f.id, { value: e.target.value })}
                />
              )}
              {f.owner !== 'me' && !automatic && (
                <label className="check">
                  <input
                    type="checkbox"
                    checked={f.required}
                    onChange={(e) => changeField(f.id, { required: e.target.checked })}
                  />{' '}
                  Obligatoire
                </label>
              )}
              <button
                type="button"
                aria-label={`Retirer ${f.label || 'le champ'}`}
                onClick={() => setFields(fields.filter((x) => x.id !== f.id))}
              >
                Retirer
              </button>
            </div>
          )
        })}
        {fields.length < MAX_FIELDS && (
          <div className="actions">
            {QUICK_FIELDS.map((q) => (
              <button
                key={q.text}
                type="button"
                className="chip"
                onClick={() => addField(q.kind, q.expected)}
              >
                + {q.text}
              </button>
            ))}
            <button
              type="button"
              className="chip"
              data-testid="signature-add-field"
              onClick={() => addField('text')}
            >
              + Autre champ
            </button>
          </div>
        )}
      </fieldset>
      {mode === 'upload' && file && (
        <details className="card" data-testid="signature-placement">
          <summary>Placer les champs et les signatures sur le document (facultatif)</summary>
          <Suspense fallback={<p role="status">Chargement de l’aperçu…</p>}>
            <PdfPlacer
              key={`${file.name}-${file.size}-${file.lastModified}`}
              file={file}
              items={placeItems}
              placements={placements}
              onChange={(key, placement) => {
                const next = { ...placements }
                if (placement) next[key] = placement
                else delete next[key]
                setPlacements(next)
              }}
            />
          </Suspense>
        </details>
      )}
      <label>
        Échéance
        <input type="date" name="expires_on" defaultValue={inTwoWeeks} required />
      </label>
      <button type="submit" className="button" disabled={busy} data-testid="signature-send-submit">
        Envoyer pour signature
      </button>
    </form>
  )
}
