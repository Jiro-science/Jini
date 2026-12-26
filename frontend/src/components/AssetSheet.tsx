import { useState } from 'react'

import {
  addAssetFiles,
  changeAssetAssignee,
  changeAssetState,
  confirmAsset,
  uploadFile,
  type AssetItem,
  type AssetView,
} from '../api'
import { formatDay, formatXaf } from '../format'
import { ASSET_LABELS } from '../labels'
import Dialog from './Dialog'
import { Choice, FormFoot } from './Fields'
import Receipts from './Receipts'

const STATES = ['new', 'good', 'needs_repair', 'out_of_service', 'sold']

/** Fiche d'un bien : l'essentiel, ses justificatifs (facture, photo), et sa gestion en bas. */
export default function AssetSheet({
  asset: a,
  tone,
  people,
  run,
  failure,
  onClose,
}: {
  asset: AssetItem
  tone: string
  people: AssetView['people']
  run: (action: () => Promise<unknown>) => Promise<boolean>
  failure: string | null
  onClose: () => void
}) {
  const [editing, setEditing] = useState<'state' | 'assignee' | null>(null)
  const [state, setState] = useState(a.state)
  const [reason, setReason] = useState('')
  const [assignee, setAssignee] = useState('')
  const facts: [string, string | null | undefined][] = [
    ['Pourquoi', a.rationale],
    ['État', ASSET_LABELS[a.state]],
    ['Attribué à', a.mine ? 'Vous' : (a.assignee ?? 'Personne')],
    ['Catégorie', a.category],
    ['Pôle', a.department],
    ['Origine', ASSET_LABELS[a.origin]],
    ['Date', formatDay(a.acquired_on)],
  ]

  async function addFiles(files: File[]): Promise<boolean> {
    return run(async () =>
      addAssetFiles(a.id, await Promise.all(files.map(async (f) => (await uploadFile(f)).id))),
    )
  }

  function save(action: () => Promise<unknown>) {
    void run(action).then((ok) => ok && setEditing(null))
  }

  return (
    <Dialog label={a.name} variant="panel" onClose={onClose} testId="asset-sheet">
      <div className="sheet">
        <div className="sheet-body">
          <h2>{a.name}</h2>
          <p className="sheet-amount">{formatXaf(a.value_xaf)}</p>
          <span className={`pill ${tone}`}>{ASSET_LABELS[a.status]}</span>
          {failure && <p role="alert">{failure}</p>}
          <dl className="details">
            {facts.map(
              ([label, value]) =>
                value && (
                  <div key={label} className="fact">
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ),
            )}
          </dl>
          <Receipts
            module="assets"
            id={a.id}
            count={a.files}
            onAdd={a.can_manage ? addFiles : undefined}
          />
        </div>
        {(a.can_manage || a.can_confirm) && (
          <div className="sheet-actions">
            {editing === null && (
              <div className="actions">
                {a.can_manage && (
                  <button
                    type="button"
                    className="button secondary"
                    data-testid="asset-assignee"
                    onClick={() => setEditing('assignee')}
                  >
                    Attribuer
                  </button>
                )}
                {a.can_manage && a.state !== 'sold' && (
                  <button
                    type="button"
                    className="button secondary"
                    data-testid="asset-state"
                    onClick={() => setEditing('state')}
                  >
                    Changer l'état
                  </button>
                )}
                {a.can_confirm && (
                  <button
                    type="button"
                    className="button"
                    data-testid="asset-confirm"
                    onClick={() => void run(() => confirmAsset(a.id))}
                  >
                    Confirmer la fiche
                  </button>
                )}
              </div>
            )}
            {editing === 'state' && (
              <form
                className="form"
                onSubmit={(event) => {
                  event.preventDefault()
                  save(() => changeAssetState(a.id, { state, reason: reason || null }))
                }}
              >
                <Choice
                  legend="État"
                  name="state"
                  value={state}
                  onChange={setState}
                  options={STATES.map((s) => ({ value: s, label: ASSET_LABELS[s] ?? s }))}
                  testId="asset-state"
                />
                <label>
                  Pourquoi (obligatoire si hors service ou vendu)
                  <input
                    name="reason"
                    required={state === 'out_of_service' || state === 'sold'}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
                <Buttons
                  testId="asset-state-submit"
                  missing={state === a.state && 'Choisissez un autre état.'}
                  onBack={() => setEditing(null)}
                />
              </form>
            )}
            {editing === 'assignee' && (
              <form
                className="form"
                onSubmit={(event) => {
                  event.preventDefault()
                  save(() => changeAssetAssignee(a.id, { assignee_id: assignee || null }))
                }}
              >
                <label>
                  Attribué à
                  <select
                    name="assignee"
                    value={assignee}
                    onChange={(e) => setAssignee(e.target.value)}
                  >
                    <option value="">Personne</option>
                    {people.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>
                <Buttons testId="asset-assignee-submit" onBack={() => setEditing(null)} />
              </form>
            )}
          </div>
        )}
      </div>
    </Dialog>
  )
}

function Buttons({
  testId,
  missing,
  onBack,
}: {
  testId: string
  missing?: string | false
  onBack: () => void
}) {
  return (
    <FormFoot submit="Enregistrer" testId={testId} missing={missing}>
      <button type="button" className="button secondary" onClick={onBack}>
        Revenir
      </button>
    </FormFoot>
  )
}
