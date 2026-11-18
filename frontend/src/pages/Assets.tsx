import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  changeAssetAssignee,
  changeAssetState,
  confirmAsset,
  declareAsset,
  fetchAssets,
  NotSignedInError,
  type AssetItem,
  type AssetView,
} from '../api'
import { ASSET_LABELS } from '../labels'
import Help from '../components/Help'

// Patrimoine (SPEC §6.E) : fiches des biens, état, attributaire, origine. Qui enregistre et gère
// est un réglage du Président. Un achat crée sa dépense (RG-14) : le bien est « en attente »
// jusqu'à son approbation, puis confirmé ; refusée, la fiche est annulée.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'asset_state_refused')
      return 'Changement impossible : pourquoi obligatoire (hors service, vendu) ; vendu est définitif.'
    if (error.code === 'department_refused')
      return 'Vous ne saisissez une dépense que pour votre pôle.'
    if (error.status === 403) return 'Cette action ne vous revient pas (réglage du Président).'
    if (error.status === 422) return 'Vérifiez les champs : nom, pourquoi, montant ou valeur.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: AssetView }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function Assets() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchAssets(controller.signal)
      .then((view) => setState({ type: 'ready', view }))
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
      setState({ type: 'ready', view: await fetchAssets() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <h1>
        Patrimoine <Help section="patrimoine" />
      </h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="asset-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.view.assets.length === 0 && <p>Aucun bien.</p>}
          <ul className="list" data-testid="assets">
            {state.view.assets.map((asset) => (
              <Asset key={asset.id} asset={asset} view={state.view} run={run} />
            ))}
          </ul>
          {state.view.can_declare && (
            <DeclareForm view={state.view} onSubmit={(body) => run(() => declareAsset(body))} />
          )}
        </>
      )}
    </main>
  )
}

const TONE: Record<string, string> = { confirmed: 'ok', pending: 'attente', cancelled: 'ko' }

function Asset({
  asset,
  view,
  run,
}: {
  asset: AssetItem
  view: AssetView
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [editing, setEditing] = useState<'state' | 'assignee' | null>(null)
  const [newState, setNewState] = useState(asset.state)
  const [reason, setReason] = useState('')
  const [assignee, setAssignee] = useState('')
  return (
    <li data-testid="asset" className={`etat-${TONE[asset.status] ?? 'attente'}`}>
      <div>
        <strong>{asset.name}</strong> · {asset.category} · {XAF.format(Number(asset.value_xaf))} XAF{' '}
        <span className={`pill ${TONE[asset.status] ?? ''}`} data-testid="asset-status">
          {ASSET_LABELS[asset.status]}
        </span>
        <br />
        <small>
          {ASSET_LABELS[asset.state]} · {ASSET_LABELS[asset.origin]} · le {asset.acquired_on}
          {asset.department && ` · ${asset.department}`}
          {` · attribué à ${asset.assignee ?? 'personne'}`}
          {asset.mine && ' (vous)'} · pourquoi : {asset.rationale}
        </small>
      </div>
      {editing === null && (asset.can_manage || asset.can_confirm) && (
        <div className="actions">
          {asset.can_confirm && (
            <button
              type="button"
              className="button"
              data-testid="asset-confirm"
              onClick={() => void run(() => confirmAsset(asset.id))}
            >
              Confirmer la fiche
            </button>
          )}
          {asset.can_manage && asset.state !== 'sold' && (
            <button
              type="button"
              className="button secondary"
              data-testid="asset-state"
              onClick={() => setEditing('state')}
            >
              Changer l'état
            </button>
          )}
          {asset.can_manage && (
            <button
              type="button"
              className="button secondary"
              data-testid="asset-assignee"
              onClick={() => setEditing('assignee')}
            >
              Attribuer
            </button>
          )}
        </div>
      )}
      {editing === 'state' && (
        <form
          className="actions"
          onSubmit={(event) => {
            event.preventDefault()
            void run(() =>
              changeAssetState(asset.id, { state: newState, reason: reason || null }),
            ).then((ok) => ok && setEditing(null))
          }}
        >
          <select name="state" value={newState} onChange={(e) => setNewState(e.target.value)}>
            {['new', 'good', 'needs_repair', 'out_of_service', 'sold'].map((s) => (
              <option key={s} value={s}>
                {ASSET_LABELS[s]}
              </option>
            ))}
          </select>
          <input
            name="reason"
            placeholder="Pourquoi (obligatoire si hors service ou vendu)"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <button type="submit" className="button" data-testid="asset-state-submit">
            Enregistrer
          </button>
        </form>
      )}
      {editing === 'assignee' && (
        <form
          className="actions"
          onSubmit={(event) => {
            event.preventDefault()
            void run(() => changeAssetAssignee(asset.id, { assignee_id: assignee || null })).then(
              (ok) => ok && setEditing(null),
            )
          }}
        >
          <select name="assignee" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
            <option value="">Personne</option>
            {view.people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <button type="submit" className="button" data-testid="asset-assignee-submit">
            Enregistrer
          </button>
        </form>
      )}
    </li>
  )
}

function DeclareForm({
  view,
  onSubmit,
}: {
  view: AssetView
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const initial = () => ({
    name: '',
    category: '',
    department_id: view.departments[0]?.id ?? '',
    origin: 'purchase',
    acquired_on: new Date().toISOString().slice(0, 10),
    rationale: '',
    state: 'new',
    assignee_id: '',
    amount: '',
    expense_category_id: view.expense_categories[0]?.id ?? '',
    paid_by: 'company',
    value: '',
    capital_movement_id: view.in_kind_movements[0]?.id ?? '',
  })
  const [form, setForm] = useState(initial)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const body: Record<string, unknown> = {
      name: form.name,
      category: form.category,
      department_id: form.department_id || null,
      origin: form.origin,
      acquired_on: form.acquired_on,
      rationale: form.rationale,
      state: form.state,
      assignee_id: form.assignee_id || null,
    }
    if (form.origin === 'purchase') {
      body.amount = form.amount.replace(/\s/g, '').replace(',', '.')
      body.expense_category_id = form.expense_category_id
      body.paid_by = form.paid_by
    }
    if (form.origin === 'donation') body.value = form.value.replace(/\s/g, '')
    if (form.origin === 'in_kind_contribution') body.capital_movement_id = form.capital_movement_id
    if (await onSubmit(body)) setForm(initial())
  }

  return (
    <form className="form" onSubmit={submit} data-testid="asset-declare">
      <h2 style={{ margin: 0 }}>Enregistrer un bien</h2>
      <label>
        Origine
        <select name="origin" value={form.origin} onChange={(e) => set('origin')(e.target.value)}>
          <option value="purchase">Achat (crée la dépense, à valider)</option>
          <option value="donation">Don (valeur estimée)</option>
          {view.in_kind_movements.length > 0 && (
            <option value="in_kind_contribution">Apport en nature</option>
          )}
        </select>
      </label>
      <label>
        Nom
        <input
          name="name"
          required
          value={form.name}
          onChange={(e) => set('name')(e.target.value)}
        />
      </label>
      <label>
        Catégorie
        <input
          name="category"
          required
          placeholder="Informatique, mobilier, véhicule…"
          value={form.category}
          onChange={(e) => set('category')(e.target.value)}
        />
      </label>
      <label>
        Pôle
        <select
          name="department_id"
          value={form.department_id}
          onChange={(e) => set('department_id')(e.target.value)}
        >
          {form.origin !== 'purchase' && <option value="">Aucun</option>}
          {view.departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      </label>
      {form.origin === 'purchase' && (
        <>
          <label>
            Montant (XAF)
            <input
              name="amount"
              inputMode="decimal"
              required
              value={form.amount}
              onChange={(e) => set('amount')(e.target.value)}
            />
          </label>
          <label>
            Catégorie de la dépense
            <select
              name="expense_category_id"
              value={form.expense_category_id}
              onChange={(e) => set('expense_category_id')(e.target.value)}
            >
              {view.expense_categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
        </>
      )}
      {form.origin === 'donation' && (
        <label>
          Valeur estimée (XAF)
          <input
            name="value"
            inputMode="numeric"
            required
            value={form.value}
            onChange={(e) => set('value')(e.target.value)}
          />
        </label>
      )}
      {form.origin === 'in_kind_contribution' && (
        <label>
          Mouvement d'apport
          <select
            name="capital_movement_id"
            value={form.capital_movement_id}
            onChange={(e) => set('capital_movement_id')(e.target.value)}
          >
            {view.in_kind_movements.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        Date
        <input
          name="acquired_on"
          type="date"
          required
          value={form.acquired_on}
          onChange={(e) => set('acquired_on')(e.target.value)}
        />
      </label>
      <label>
        Attribué à
        <select
          name="assignee_id"
          value={form.assignee_id}
          onChange={(e) => set('assignee_id')(e.target.value)}
        >
          <option value="">Personne</option>
          {view.people.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Pourquoi l'acquisition
        <input
          name="rationale"
          required
          minLength={3}
          value={form.rationale}
          onChange={(e) => set('rationale')(e.target.value)}
        />
      </label>
      <button type="submit" className="button" data-testid="asset-declare-submit">
        Enregistrer
      </button>
    </form>
  )
}
