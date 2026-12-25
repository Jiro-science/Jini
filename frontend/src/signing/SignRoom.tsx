import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from 'react'

import { fetchBytes, type SignatureField } from '../api'
import Dialog from '../components/Dialog'
import FieldInputs from '../components/FieldInputs'
import { formatDay } from '../format'
import { filled, inputFor, inputHint, isAutomatic, missing } from '../signatureFields'
import { PAD, spotStyle, toPath } from './drawing'
import SignaturePad from './SignaturePad'
import '../signing.css'

// Le lecteur de PDF est lourd : chargé seulement ici.
const PdfPages = lazy(() => import('./PdfPages'))

const TODO: Record<SignatureField['kind'], string> = {
  signature: 'Signer ici',
  text: 'À remplir',
  date: 'Date',
  checkbox: 'Cocher',
  mention: 'À recopier',
  address: 'Adresse',
  number: 'Nombre',
  amount: 'Montant',
  phone: 'Téléphone',
  id_number: 'N° de pièce',
  full_name: 'Nom',
  email: 'Adresse mail',
  signing_date: 'Date du jour',
}

/**
 * Signer sur le document : il s'affiche en entier, ses champs à remplir dessus. Le bouton du bas
 * mène au champ suivant, puis au consentement. Même écran pour un signataire de Jini et pour un
 * signataire extérieur, sur ordinateur comme sur téléphone.
 */
export default function SignRoom({
  title,
  source,
  fields,
  consent,
  failure,
  extra,
  canConfirm = true,
  declaredName,
  onSign,
  onClose,
}: {
  title: string
  /** Adresse du document, demandée à l'ouverture (lien à usage unique). */
  source: () => Promise<string>
  fields: SignatureField[]
  consent: string
  failure: string | null
  /** Ce qu'il faut encore donner avant de signer (code reçu par mail). */
  extra?: ReactNode
  canConfirm?: boolean
  /** Signataire extérieur : son nom, prérempli, qu'il confirme ou corrige. */
  declaredName?: string
  onSign: (values: Record<string, string>) => Promise<boolean>
  onClose: () => void
}) {
  const [data, setData] = useState<ArrayBuffer | null>(null)
  const [unreadable, setUnreadable] = useState(false)
  const [values, setValues] = useState<Record<string, string>>(() =>
    declaredName === undefined
      ? {}
      : Object.fromEntries(
          fields.filter((f) => f.kind === 'full_name').map((f) => [f.id, declaredName]),
        ),
  )
  const [editing, setEditing] = useState<SignatureField | null>(null)
  const [finishing, setFinishing] = useState(false)
  const [agreed, setAgreed] = useState(false)
  const [busy, setBusy] = useState(false)
  const opened = useRef(false)

  useEffect(() => {
    if (opened.current) return
    opened.current = true
    source()
      .then(fetchBytes)
      .then(setData)
      .catch(() => setUnreadable(true))
  }, [source])

  const placed = fields.filter((f) => f.place)
  const loose = fields.filter((f) => !f.place)
  const left = placed.filter((f) => f.required && !filled(f, values))

  function open(field: SignatureField) {
    document
      .querySelector(`[data-field="${field.id}"]`)
      ?.scrollIntoView({ block: 'center', behavior: 'smooth' })
    if (field.kind === 'checkbox')
      setValues({ ...values, [field.id]: values[field.id] === 'oui' ? 'non' : 'oui' })
    else setEditing(field)
  }

  function store(value: string) {
    if (!editing) return
    const next = { ...values, [editing.id]: value }
    // Une signature dessinée sert à tous les endroits où la même personne signe.
    if (editing.kind === 'signature')
      for (const f of placed) if (f.kind === 'signature' && !next[f.id]) next[f.id] = value
    setValues(next)
    setEditing(null)
  }

  return (
    <Dialog label={title} variant="room" onClose={onClose} testId="sign-room">
      <h2>{title}</h2>
      <div className="room-document">
        {unreadable && (
          <p role="alert" className="notice">
            Le document ne s'ouvre pas. Fermez cette page, puis réessayez.
          </p>
        )}
        {data && (
          <Suspense fallback={<p role="status">Ouverture du document…</p>}>
            <PdfPages
              data={data}
              overlay={(page) =>
                placed
                  .filter((f) => f.place?.page === page)
                  .map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      className={`spot ${f.kind}${filled(f, values) ? ' done' : ''}`}
                      data-field={f.id}
                      data-testid="sign-spot"
                      aria-label={`${f.label}${isAutomatic(f, values) ? ', écrit par Jini' : filled(f, values) ? ', rempli' : ', à remplir'}`}
                      style={f.place ? spotStyle(f.place) : undefined}
                      disabled={isAutomatic(f, values)}
                      onClick={() => open(f)}
                    >
                      <SpotContent field={f} value={values[f.id]} />
                    </button>
                  ))
              }
            />
          </Suspense>
        )}
      </div>
      <div className="room-bar">
        {failure && <p role="alert">{failure}</p>}
        {!finishing && (
          <>
            <p>
              {left.length === 0
                ? 'Tout est rempli.'
                : left.length === 1
                  ? 'Encore 1 champ à remplir.'
                  : `Encore ${left.length} champs à remplir.`}
            </p>
            {left[0] ? (
              <button
                type="button"
                className="button"
                data-testid="sign-next"
                disabled={!data}
                onClick={() => left[0] && open(left[0])}
              >
                {left[0].kind === 'signature' ? 'Signer' : 'Remplir le champ suivant'}
              </button>
            ) : (
              <button
                type="button"
                className="button"
                data-testid="sign-finish"
                disabled={!data}
                onClick={() => setFinishing(true)}
              >
                Terminer
              </button>
            )}
          </>
        )}
        {finishing && (
          <div className="form" data-testid="signature-consent">
            <FieldInputs fields={loose} values={values} onChange={setValues} />
            {extra}
            <details>
              <summary>Le texte que vous acceptez</summary>
              <p className="consent">{consent}</p>
            </details>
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
                className="button secondary"
                onClick={() => setFinishing(false)}
              >
                Revenir au document
              </button>
              <button
                type="button"
                className="button"
                disabled={!agreed || busy || !canConfirm || missing(fields, values)}
                data-testid="signature-confirm"
                onClick={() => {
                  setBusy(true)
                  void onSign(values).finally(() => setBusy(false))
                }}
              >
                Signer définitivement
              </button>
            </div>
          </div>
        )}
      </div>
      {editing && (
        <Dialog label={editing.label} onClose={() => setEditing(null)}>
          {editing.kind === 'signature' ? (
            <div className="form">
              <h2>Votre signature</h2>
              <SignaturePad onDone={store} />
            </div>
          ) : (
            <ValueForm field={editing} value={values[editing.id] ?? ''} onDone={store} />
          )}
        </Dialog>
      )}
    </Dialog>
  )
}

function SpotContent({ field, value }: { field: SignatureField; value?: string }) {
  if (field.kind === 'checkbox') return value === 'oui' ? '✓' : ''
  if (!value) return TODO[field.kind]
  if (field.kind === 'signature')
    return (
      <svg viewBox={`0 0 ${PAD.width} ${PAD.height}`}>
        <path className="ink" d={toPath(value)} />
      </svg>
    )
  return field.kind === 'date' ? formatDay(value) : value
}

function ValueForm({
  field,
  value: start,
  onDone,
}: {
  field: SignatureField
  value: string
  onDone: (value: string) => void
}) {
  const [value, setValue] = useState(
    () => start || (field.kind === 'date' ? new Date().toISOString().slice(0, 10) : ''),
  )
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault()
        onDone(value.trim())
      }}
    >
      <h2>{field.label}</h2>
      <label>
        {field.kind === 'mention' ? `Recopiez : « ${field.expected} »` : field.label}
        <input
          {...inputFor(field.kind)}
          value={value}
          maxLength={200}
          required={field.required}
          data-testid="signature-field-input"
          onChange={(e) => setValue(e.target.value)}
        />
        {inputHint(field) && <small>{inputHint(field)}</small>}
      </label>
      <button type="submit" className="button" data-testid="sign-value-done">
        Valider
      </button>
    </form>
  )
}
