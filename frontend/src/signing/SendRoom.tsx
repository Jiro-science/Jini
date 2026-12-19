import { lazy, Suspense, useEffect, useState, type FormEvent, type PointerEvent } from 'react'

import {
  ApiError,
  fetchBytes,
  fileLink,
  prepareForSignature,
  uploadFile,
  type FieldKind,
  type FieldPlace,
  type Person,
} from '../api'
import Dialog from '../components/Dialog'
import FileDrop from '../components/FileDrop'
import Icon from '../components/Icon'
import type { ReadyDocument } from '../readyDocument'
import { spotStyle } from './drawing'

// Le lecteur de PDF est lourd : chargé seulement ici.
const PdfPages = lazy(() => import('./PdfPages'))

// Envoyer un document à signer, en trois étapes : le document (tout format, mis en PDF), qui
// signe, et où. Chaque signataire a sa teinte ; ses champs se posent sur la page et se déplacent.

type Signer = { key: number; external: boolean; user_id: string; name: string; email: string }
type Spot = {
  key: number
  signer: number
  kind: FieldKind
  label: string
  required: boolean
  expected: string
  place: FieldPlace
}

const KINDS: { kind: FieldKind; label: string; width: number; height: number }[] = [
  { kind: 'signature', label: 'Signature', width: 0.3, height: 0.085 },
  { kind: 'date', label: 'Date', width: 0.18, height: 0.028 },
  { kind: 'text', label: 'Texte', width: 0.28, height: 0.028 },
  { kind: 'checkbox', label: 'Case', width: 0.034, height: 0.024 },
  { kind: 'mention', label: 'Mention', width: 0.34, height: 0.028 },
]
const TINTS = ['green', 'blue', 'yellow']
const FORMATS = '.pdf,.docx,.xlsx,.jpg,.jpeg,.png'

function refusal(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'conversion_unavailable')
      return 'La conversion en PDF ne répond pas. Réessayez, ou envoyez un PDF.'
    if (error.code === 'conversion_failed')
      return 'Ce document ne se convertit pas en PDF. Enregistrez-le en PDF, puis renvoyez-le.'
    if (error.status === 415 || error.status === 413)
      return 'Fichier refusé : PDF, Word, Excel, JPG ou PNG, sans macro, 20 Mo au plus.'
  }
  return "Le document n'est pas arrivé. Réessayez dans un instant."
}

export default function SendRoom({
  people,
  ready = null,
  failure,
  onSend,
  onClose,
}: {
  people: Person[]
  // Document déjà dans Jini (créé depuis un modèle) : on passe aux signataires.
  ready?: ReadyDocument | null
  failure: string | null
  onSend: (body: Record<string, unknown>) => Promise<boolean>
  onClose: () => void
}) {
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const [file, setFile] = useState<{ id: string; data: ArrayBuffer } | null>(null)
  const [pages, setPages] = useState(1)
  const [busy, setBusy] = useState(false)
  const [refused, setRefused] = useState<string | null>(null)
  const [title, setTitle] = useState(ready?.title ?? '')
  const [message, setMessage] = useState('')
  const [sequential, setSequential] = useState(true)
  // Échéance proposée : dans deux semaines (calculée une fois).
  const [expires, setExpires] = useState(() =>
    new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10),
  )
  const [signers, setSigners] = useState<Signer[]>([newSigner(1)])
  const [spots, setSpots] = useState<Spot[]>([])
  const [current, setCurrent] = useState(1)
  const [chosen, setChosen] = useState<number | null>(null)

  useEffect(() => {
    if (!ready) return
    let left = false
    fileLink(ready.id)
      .then(fetchBytes)
      .then((data) => {
        if (left) return
        setFile({ id: ready.id, data })
        setStep(2)
      })
      .catch((error: unknown) => !left && setRefused(refusal(error)))
    return () => {
      left = true
    }
  }, [ready])

  async function load([picked]: File[]) {
    if (!picked) return
    setBusy(true)
    setRefused(null)
    try {
      const stored = await uploadFile(picked)
      const ready = stored.kind === 'pdf' ? stored : await prepareForSignature(stored.id)
      const data =
        ready.id === stored.id
          ? await picked.arrayBuffer()
          : await fetchBytes(await fileLink(ready.id))
      setFile({ id: ready.id, data })
      setTitle((old) => old || picked.name.replace(/\.[^.]+$/, '').slice(0, 160))
      setSpots([])
    } catch (error) {
      setRefused(refusal(error))
    } finally {
      setBusy(false)
    }
  }

  function who(signer: Signer): string {
    if (signer.external) return signer.name.trim() || 'Personne extérieure'
    const person = people.find((p) => p.user_id === signer.user_id)
    return person ? `${person.given_name} ${person.family_name}` : 'À choisir'
  }

  function tint(key: number): string {
    return TINTS[signers.findIndex((s) => s.key === key) % TINTS.length] ?? 'green'
  }

  // Le champ arrive au milieu de ce qu'on voit du document.
  function visibleSpot(): { page: number; y: number } {
    const area = document.querySelector('.room .room-document')?.getBoundingClientRect()
    const middle = area ? area.top + area.height / 2 : window.innerHeight / 2
    for (const node of document.querySelectorAll<HTMLElement>('.room .pdf-page')) {
      const box = node.getBoundingClientRect()
      if (box.bottom >= middle)
        return { page: Number(node.dataset.page), y: Math.max(0, (middle - box.top) / box.height) }
    }
    return { page: pages, y: 0.8 }
  }

  function add(kind: FieldKind) {
    const model = KINDS.find((k) => k.kind === kind)
    if (!model) return
    const { page, y } = visibleSpot()
    const here = spots.filter((s) => s.place.page === page).length
    const key = nextKey(spots)
    setSpots([
      ...spots,
      {
        key,
        signer: current,
        kind,
        label: model.label,
        required: true,
        expected: kind === 'mention' ? 'Lu et approuvé' : '',
        place: {
          page,
          x: 0.1 + (here % 3) * 0.05,
          y: round(Math.min(1 - model.height, y + (here % 4) * 0.03)),
          width: model.width,
          height: model.height,
        },
      },
    ])
    setChosen(key)
  }

  function change(key: number, patch: Partial<Spot>) {
    setSpots((all) => all.map((s) => (s.key === key ? { ...s, ...patch } : s)))
  }

  function fieldsOf(signer: Signer) {
    return spots
      .filter((s) => s.signer === signer.key)
      .map((s) => ({
        label: s.label.trim() || 'Champ',
        kind: s.kind,
        required: s.required,
        expected: s.kind === 'mention' ? s.expected.trim() : null,
        place: s.place,
      }))
  }

  async function send() {
    if (!file) return
    setBusy(true)
    await onSend({
      title: title.trim(),
      message: message.trim() || null,
      file_id: file.id,
      sequential,
      expires_at: new Date(`${expires}T23:59:00`).toISOString(),
      signers: signers.map((s) =>
        s.external
          ? { email: s.email.trim(), name: s.name.trim(), fields: fieldsOf(s) }
          : { user_id: s.user_id, fields: fieldsOf(s) },
      ),
    })
    setBusy(false)
  }

  function toPlacing(event: FormEvent) {
    event.preventDefault()
    setCurrent(signers[0]?.key ?? 1)
    setStep(3)
  }

  const selected = spots.find((s) => s.key === chosen)
  const unsigned = signers.filter(
    (s) => !spots.some((spot) => spot.signer === s.key && spot.kind === 'signature'),
  )

  return (
    <Dialog
      label="Faire signer un document"
      variant="room"
      onClose={onClose}
      testId="signature-send"
    >
      <h2>{step === 3 ? title : 'Faire signer un document'}</h2>
      <ol className="steps-bar">
        {['Document', 'Signataires', 'Emplacements'].map((label, i) => (
          <li key={label} aria-current={step === i + 1 ? 'step' : undefined}>
            {label}
          </li>
        ))}
      </ol>

      {step === 1 && (
        <div className="room-form">
          <FileDrop
            label={busy ? 'Préparation du document…' : 'Choisir le document'}
            hint="PDF, Word, Excel ou photo, 20 Mo au plus"
            accept={FORMATS}
            busy={busy}
            onFiles={(files) => void load(files)}
            testId="signature-file"
          />
          {refused && (
            <p role="alert" className="notice">
              {refused}
            </p>
          )}
          {file && (
            <form
              className="form"
              onSubmit={(event) => {
                event.preventDefault()
                setStep(2)
              }}
            >
              <label>
                Nom du document
                <input
                  name="title"
                  required
                  minLength={2}
                  maxLength={160}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </label>
              <button type="submit" className="button" data-testid="send-next">
                Choisir les signataires
              </button>
            </form>
          )}
        </div>
      )}

      {step === 2 && (
        <form className="form room-form" onSubmit={toPlacing}>
          {signers.map((s, index) => (
            <SignerRow
              key={s.key}
              signer={s}
              rank={index + 1}
              tint={tint(s.key)}
              people={people}
              onChange={(patch) =>
                setSigners(signers.map((o) => (o.key === s.key ? { ...o, ...patch } : o)))
              }
              onRemove={
                signers.length > 1
                  ? () => {
                      setSigners(signers.filter((o) => o.key !== s.key))
                      setSpots(spots.filter((spot) => spot.signer !== s.key))
                    }
                  : undefined
              }
            />
          ))}
          {signers.length < 20 && (
            <button
              type="button"
              className="button secondary"
              data-testid="signature-add-signer"
              onClick={() => setSigners([...signers, newSigner(nextKey(signers))])}
            >
              Ajouter un signataire
            </button>
          )}
          {signers.length > 1 && (
            <label className="check">
              <input
                type="checkbox"
                checked={sequential}
                onChange={(e) => setSequential(e.target.checked)}
              />{' '}
              Chacun son tour, dans cet ordre
            </label>
          )}
          <label>
            À signer avant le
            <input
              type="date"
              name="expires_on"
              value={expires}
              required
              onChange={(e) => setExpires(e.target.value)}
            />
          </label>
          <label>
            Message (facultatif)
            <input
              name="message"
              maxLength={2000}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
            />
          </label>
          <div className="actions">
            <button type="button" className="button secondary" onClick={() => setStep(1)}>
              Revenir
            </button>
            <button type="submit" className="button" data-testid="send-next">
              Placer les signatures
            </button>
          </div>
        </form>
      )}

      {step === 3 && file && (
        <>
          <div className="room-tools">
            {signers.length > 1 && (
              <select
                aria-label="Pour qui"
                className={`tint-${tint(current)}`}
                value={current}
                onChange={(e) => setCurrent(Number(e.target.value))}
                data-testid="place-signer"
              >
                {signers.map((s) => (
                  <option key={s.key} value={s.key}>
                    {who(s)}
                  </option>
                ))}
              </select>
            )}
            {KINDS.map((k) => (
              <button
                key={k.kind}
                type="button"
                data-testid={`place-${k.kind}`}
                onClick={() => add(k.kind)}
              >
                <Icon name="plus" />
                {k.label}
              </button>
            ))}
          </div>
          <div className="room-document">
            <Suspense fallback={<p role="status">Ouverture du document…</p>}>
              <PdfPages
                data={file.data}
                onReady={setPages}
                overlay={(page) =>
                  spots
                    .filter((s) => s.place.page === page)
                    .map((s) => (
                      <Movable
                        key={s.key}
                        spot={s}
                        tint={tint(s.signer)}
                        chosen={s.key === chosen}
                        caption={s.kind === 'checkbox' ? '' : s.label}
                        onChoose={() => setChosen(s.key)}
                        onMove={(place) => change(s.key, { place })}
                      />
                    ))
                }
              />
            </Suspense>
          </div>
          <div className="room-bar">
            {failure && <p role="alert">{failure}</p>}
            {selected ? (
              <div className="spot-editor" data-testid="spot-editor">
                {selected.kind !== 'signature' && (
                  <input
                    aria-label="Nom du champ"
                    value={selected.label}
                    maxLength={80}
                    minLength={2}
                    onChange={(e) => change(selected.key, { label: e.target.value })}
                  />
                )}
                {selected.kind === 'mention' && (
                  <input
                    aria-label="Texte exact à recopier"
                    value={selected.expected}
                    maxLength={120}
                    onChange={(e) => change(selected.key, { expected: e.target.value })}
                  />
                )}
                {pages > 1 && (
                  <select
                    aria-label="Page"
                    value={selected.place.page}
                    onChange={(e) =>
                      change(selected.key, {
                        place: { ...selected.place, page: Number(e.target.value) },
                      })
                    }
                  >
                    {Array.from({ length: pages }, (_, i) => (
                      <option key={i} value={i + 1}>
                        Page {i + 1}
                      </option>
                    ))}
                  </select>
                )}
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => {
                    setSpots(spots.filter((s) => s.key !== selected.key))
                    setChosen(null)
                  }}
                >
                  Retirer
                </button>
                <button type="button" className="button secondary" onClick={() => setChosen(null)}>
                  C'est bon
                </button>
              </div>
            ) : (
              <>
                <p>
                  {unsigned.length > 0
                    ? `Posez une signature pour ${unsigned.map(who).join(', ')}.`
                    : 'Déplacez les champs du doigt ou à la souris.'}
                </p>
                <div className="actions">
                  <button type="button" className="button secondary" onClick={() => setStep(2)}>
                    Revenir
                  </button>
                  <button
                    type="button"
                    className="button"
                    disabled={busy || unsigned.length > 0}
                    data-testid="signature-send-submit"
                    onClick={() => void send()}
                  >
                    Envoyer
                  </button>
                </div>
              </>
            )}
          </div>
        </>
      )}
    </Dialog>
  )
}

function newSigner(key: number): Signer {
  return { key, external: false, user_id: '', name: '', email: '' }
}

function nextKey(items: { key: number }[]): number {
  return Math.max(0, ...items.map((i) => i.key)) + 1
}

function SignerRow({
  signer,
  rank,
  tint,
  people,
  onChange,
  onRemove,
}: {
  signer: Signer
  rank: number
  tint: string
  people: Person[]
  onChange: (patch: Partial<Signer>) => void
  onRemove?: () => void
}) {
  return (
    <fieldset className={`signer-row tint-${tint}`} data-testid="signature-signer">
      <legend>Signataire {rank}</legend>
      <label>
        Personne
        <select
          value={signer.external ? 'external' : signer.user_id}
          required
          data-testid="signature-person"
          onChange={(e) =>
            onChange(
              e.target.value === 'external'
                ? { external: true, user_id: '' }
                : { external: false, user_id: e.target.value },
            )
          }
        >
          <option value="">Choisir…</option>
          <option value="external">Une personne extérieure</option>
          {people.map((p) => (
            <option key={p.user_id} value={p.user_id}>
              {p.given_name} {p.family_name}
            </option>
          ))}
        </select>
      </label>
      {signer.external && (
        <>
          <label>
            Nom
            <input
              name="signer-name"
              value={signer.name}
              required
              onChange={(e) => onChange({ name: e.target.value })}
            />
          </label>
          <label>
            Adresse mail
            <input
              name="signer-email"
              type="email"
              value={signer.email}
              required
              onChange={(e) => onChange({ email: e.target.value })}
            />
          </label>
        </>
      )}
      {onRemove && (
        <button type="button" className="button secondary" onClick={onRemove}>
          Retirer
        </button>
      )}
    </fieldset>
  )
}

/** Un champ posé : on le glisse, on tire son coin, ou on le bouge aux flèches du clavier. */
function Movable({
  spot,
  tint,
  chosen,
  caption,
  onChoose,
  onMove,
}: {
  spot: Spot
  tint: string
  chosen: boolean
  caption: string
  onChoose: () => void
  onMove: (place: FieldPlace) => void
}) {
  const [start, setStart] = useState<{
    x: number
    y: number
    place: FieldPlace
    resize: boolean
  } | null>(null)

  function begin(event: PointerEvent<HTMLElement>, resize: boolean) {
    event.stopPropagation()
    event.currentTarget.setPointerCapture(event.pointerId)
    onChoose()
    setStart({ x: event.clientX, y: event.clientY, place: spot.place, resize })
  }

  function drag(event: PointerEvent<HTMLElement>) {
    if (!start) return
    event.stopPropagation()
    const page = event.currentTarget.closest('.pdf-page')?.getBoundingClientRect()
    if (!page) return
    const dx = (event.clientX - start.x) / page.width
    const dy = (event.clientY - start.y) / page.height
    onMove(start.resize ? resized(start.place, dx, dy) : moved(start.place, dx, dy))
  }

  const handlers = (resize: boolean) => ({
    onPointerDown: (event: PointerEvent<HTMLElement>) => begin(event, resize),
    onPointerMove: drag,
    onPointerUp: () => setStart(null),
    onPointerCancel: () => setStart(null),
  })

  return (
    <div
      role="button"
      tabIndex={0}
      className={`spot placing tint-${tint} ${spot.kind}${chosen ? ' chosen' : ''}`}
      style={spotStyle(spot.place)}
      data-testid="placed-spot"
      aria-label={`${spot.label}, page ${spot.place.page}`}
      onKeyDown={(event) => {
        const step = {
          ArrowLeft: [-1, 0],
          ArrowRight: [1, 0],
          ArrowUp: [0, -1],
          ArrowDown: [0, 1],
        }[event.key]
        if (step) {
          event.preventDefault()
          onMove(moved(spot.place, (step[0] ?? 0) * 0.01, (step[1] ?? 0) * 0.01))
        }
        if (event.key === 'Enter') onChoose()
      }}
      {...handlers(false)}
    >
      {caption}
      {chosen && <span className="spot-corner" {...handlers(true)} />}
    </div>
  )
}

const round = (value: number) => Math.round(value * 10000) / 10000
const within = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

function moved(p: FieldPlace, dx: number, dy: number): FieldPlace {
  return {
    ...p,
    x: round(within(p.x + dx, 0, 1 - p.width)),
    y: round(within(p.y + dy, 0, 1 - p.height)),
  }
}

function resized(p: FieldPlace, dx: number, dy: number): FieldPlace {
  return {
    ...p,
    width: round(within(p.width + dx, 0.02, 1 - p.x)),
    height: round(within(p.height + dy, 0.015, 1 - p.y)),
  }
}
