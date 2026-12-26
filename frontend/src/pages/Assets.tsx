import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  declareAsset,
  fetchAssets,
  NotSignedInError,
  type AssetItem,
  type AssetView,
} from '../api'
import { fetchExpenseRequests, type RequestItem } from '../expenseRequests'
import { ASSET_LABELS } from '../labels'
import AssetSheet from '../components/AssetSheet'
import {
  AmountField,
  Choice,
  DateField,
  FormFoot,
  Optional,
  ShortChoice,
  Why,
} from '../components/Fields'
import FilteredList from '../components/FilteredList'
import FileDrop from '../components/FileDrop'
import Help from '../components/Help'
import NewItem from '../components/NewItem'
import { uploadAll, uploadFailure } from '../uploads'
import { Facts } from '../components/Totals'
import { formatDay, formatXaf, isoToday } from '../format'
import { COMPANY_START } from '../months'
import PageHeader from '../components/PageHeader'
import { RecordRow } from '../components/Records'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Patrimoine (SPEC §6.E) : fiches des biens, état, attributaire, origine. Qui enregistre et gère
// est un réglage du Président. Un achat crée sa dépense (RG-14) : le bien est « en attente »
// jusqu'à son approbation, puis confirmé ; refusée, la fiche est annulée.

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'asset_state_refused')
      return 'Changement impossible : pourquoi obligatoire (hors service, vendu) ; vendu est définitif.'
    if (error.code === 'expense_request_linked') return 'Cet achat a déjà sa fiche.'
    if (error.code === 'expense_request_open') return "Clôturez d'abord la demande de dépense."
    if (error.code === 'asset_in_future') return 'La date est dans le futur : corrigez-la.'
    if (error.code === 'department_refused')
      return 'Vous ne saisissez une dépense que pour votre pôle.'
    if (error.status === 403) return 'Cette action ne vous revient pas (réglage du Président).'
    if (error.status === 422) return 'Vérifiez les champs : nom, pourquoi, montant ou valeur.'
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
  const [openId, setOpenId] = useState<string | null>(null)
  const opened = state.type === 'ready' && state.view.assets.find((a) => a.id === openId)
  // Achat d'une demande de dépense clôturée (« #achat-… ») : la fiche s'ouvre déjà remplie.
  const [boughtId] = useState(() => /^#achat-([0-9a-f-]{36})$/.exec(window.location.hash)?.[1])
  const [bought, setBought] = useState<RequestItem | null | undefined>(boughtId ? undefined : null)

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchAssets(controller.signal),
      (view) => setState({ type: 'ready', view }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
    })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!boughtId) return
    const controller = new AbortController()
    fetchExpenseRequests(controller.signal).then(
      (all) => setBought(all.find((r) => r.id === boughtId && r.can_make_asset) ?? null),
      () => !controller.signal.aborted && setBought(null),
    )
    return () => controller.abort()
  }, [boughtId])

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
      <PageHeader
        title="Patrimoine"
        help={<Help section="patrimoine" />}
        lead="Ce que l’entreprise possède, et où."
        action={
          state.type === 'ready' &&
          state.view.can_declare &&
          bought !== undefined && (
            <NewItem
              label="Nouveau bien"
              testId="asset-new"
              done="Le bien est ajouté au patrimoine."
              failure={failure}
              initiallyOpen={bought !== null}
            >
              {(closing) => (
                <DeclareForm
                  view={state.view}
                  bought={bought}
                  onSubmit={closing(async (body: Record<string, unknown>) => {
                    const made = await run(() => declareAsset(body))
                    // La suivante est une fiche vide.
                    if (made) setBought(null)
                    return made
                  })}
                />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="asset-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.view.assets.length === 0 && <p>Aucun bien.</p>}
          {state.view.assets.length > 0 && (
            <div className="panel">
              <Owned assets={state.view.assets} />
              <FilteredList
                rows={state.view.assets}
                text={(a) => `${a.name} ${a.category} ${a.rationale} ${a.assignee ?? ''}`}
                placeholder="Chercher un bien, une plaque…"
                all="Tous"
                kinds={[
                  { key: 'confirmed', label: 'Confirmés', keeps: (a) => a.status === 'confirmed' },
                  { key: 'pending', label: 'À confirmer', keeps: (a) => a.status === 'pending' },
                  ...(state.view.assets.some((a) => a.status === 'cancelled')
                    ? [
                        {
                          key: 'cancelled',
                          label: 'Annulés',
                          keeps: (a: AssetItem) => a.status === 'cancelled',
                        },
                      ]
                    : []),
                ]}
                label="Filtrer par état"
                testId="asset-filters"
                listTestId="assets"
              >
                {(a) => (
                  <RecordRow
                    key={a.id}
                    testId="asset"
                    title={a.name}
                    note={a.rationale}
                    dateLabel="Acquis le"
                    date={formatDay(a.acquired_on)}
                    status={{
                      label: ASSET_LABELS[a.status] ?? a.status,
                      tone: TONE[a.status],
                      testId: 'asset-status',
                    }}
                    amount={formatXaf(a.value_xaf)}
                    onOpen={() => setOpenId(a.id)}
                  />
                )}
              </FilteredList>
            </div>
          )}
          {opened && (
            <AssetSheet
              key={opened.id}
              asset={opened}
              tone={TONE[opened.status] ?? ''}
              people={state.view.people}
              run={run}
              failure={failure}
              onClose={() => setOpenId(null)}
            />
          )}
        </>
      )}
    </main>
  )
}

const TONE: Record<string, string> = { confirmed: 'ok', pending: 'attente', cancelled: 'ko' }

function Owned({ assets }: { assets: AssetItem[] }) {
  // Vendu : l'entreprise ne le possède plus.
  const owned = assets.filter((a) => a.status === 'confirmed' && a.state !== 'sold')
  const pending = assets.filter((a) => a.status === 'pending').length
  const latest = owned.reduce<AssetItem | null>(
    (best, a) => (best && best.acquired_on >= a.acquired_on ? best : a),
    null,
  )
  return (
    <Facts
      testId="asset-totals"
      facts={[
        {
          label: "Valeur totale à l'acquisition",
          value: formatXaf(owned.reduce((sum, a) => sum + Number(a.value_xaf), 0)),
          note: `${owned.length} bien${owned.length > 1 ? 's' : ''}, hors biens vendus`,
        },
        {
          label: 'Biens confirmés',
          value: owned.length,
          note: pending ? `${pending} à confirmer` : 'aucun à confirmer',
        },
        {
          label: 'Dernière acquisition',
          value: latest ? formatXaf(latest.value_xaf) : '—',
          note: latest ? `${latest.name}, ${formatDay(latest.acquired_on)}` : undefined,
        },
      ]}
    />
  )
}

function DeclareForm({
  view,
  bought,
  onSubmit,
}: {
  view: AssetView
  /** Déjà payé par une demande : ni prix ni dépense à ressaisir. */
  bought: RequestItem | null
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [today] = useState(isoToday)
  const initial = () => ({
    name: bought?.description ?? '',
    category: bought?.category ?? '',
    department_id: bought?.department_id ?? view.departments[0]?.id ?? '',
    origin: 'purchase',
    acquired_on: bought?.payments.find((p) => p.status === 'paid')?.spent_on ?? today,
    rationale: bought?.rationale ?? '',
    state: 'new',
    assignee_id: bought?.beneficiary_id ?? '',
    amount: '',
    expense_category_id: view.expense_categories[0]?.id ?? '',
    paid_by: 'company',
    value: '',
    capital_movement_id: view.in_kind_movements[0]?.id ?? '',
  })
  const [form, setForm] = useState(initial)
  const [files, setFiles] = useState<File[]>([])
  const [sending, setSending] = useState(false)
  const [refused, setRefused] = useState<string | null>(null)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSending(true)
    await send()
    setSending(false)
  }

  async function send() {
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
    if (bought) body.request_id = bought.id
    else if (form.origin === 'purchase') {
      body.amount = form.amount.replace(/\s/g, '').replace(',', '.')
      body.expense_category_id = form.expense_category_id
      body.paid_by = form.paid_by
    }
    if (form.origin === 'donation') body.value = form.value.replace(/\s/g, '')
    if (form.origin === 'in_kind_contribution') body.capital_movement_id = form.capital_movement_id
    try {
      body.file_ids = await uploadAll(files)
    } catch (error) {
      setRefused(uploadFailure(error))
      return
    }
    await onSubmit(body)
  }

  return (
    <form className="form" onSubmit={submit} data-testid="asset-declare">
      <h2>Nouveau bien</h2>
      {bought ? (
        <p className="notice" data-testid="asset-bought">
          Acheté {formatXaf(bought.paid_xaf)} par la demande « {bought.description} ». Ses
          justificatifs suivent la fiche.
        </p>
      ) : (
        <Choice
          legend="D'où vient-il ?"
          name="origin"
          cards
          value={form.origin}
          onChange={set('origin')}
          options={[
            { value: 'purchase', label: 'Un achat', help: 'Crée aussi la dépense, à valider.' },
            { value: 'donation', label: 'Un don', help: 'Vous estimez sa valeur.' },
            ...(view.in_kind_movements.length > 0
              ? [
                  {
                    value: 'in_kind_contribution',
                    label: 'Un apport en nature',
                    help: "Lié à un mouvement d'apport.",
                  },
                ]
              : []),
          ]}
        />
      )}
      {!bought && form.origin === 'purchase' && (
        <AmountField
          label="Prix d'achat"
          name="amount"
          value={form.amount}
          onChange={set('amount')}
          first={false}
        />
      )}
      {form.origin === 'donation' && (
        <AmountField
          label="Valeur estimée"
          name="value"
          integer
          value={form.value}
          onChange={set('value')}
          first={false}
        />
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
      <FileDrop
        label="Joindre la facture ou une photo"
        files={files}
        multiple
        onFiles={(chosen) => {
          setFiles(chosen)
          setRefused(null)
        }}
        testId="asset-files"
      />
      {refused && <p role="alert">{refused}</p>}
      <label>
        Nom
        <input
          name="name"
          required
          placeholder="Ex. : Toyota Corolla GR-118-CD"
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
      <Why
        label="Pourquoi l'acquisition"
        placeholder="Ex. : remplacer le véhicule accidenté"
        value={form.rationale}
        onChange={set('rationale')}
      />
      <DateField
        label="Acquis le"
        name="acquired_on"
        required
        min={COMPANY_START}
        max={today}
        value={form.acquired_on}
        onChange={set('acquired_on')}
      />
      {!bought && form.origin === 'purchase' && (
        <ShortChoice
          legend="Catégorie de la dépense"
          name="expense_category_id"
          value={form.expense_category_id}
          onChange={set('expense_category_id')}
          options={view.expense_categories.map((c) => ({ value: c.id, label: c.name }))}
        />
      )}
      {!bought && (
        <ShortChoice
          legend="Pôle"
          name="department_id"
          value={form.department_id}
          onChange={set('department_id')}
          options={[
            ...(form.origin === 'purchase' ? [] : [{ value: '', label: 'Aucun' }]),
            ...view.departments.map((d) => ({ value: d.id, label: d.name })),
          ]}
        />
      )}
      <Optional label="Attribuer à quelqu'un" testId="asset-assign" open={form.assignee_id !== ''}>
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
      </Optional>
      <FormFoot
        outcome={
          bought
            ? 'Sa dépense est déjà faite : elle ne sera pas comptée deux fois.'
            : form.origin === 'purchase'
              ? "Le bien sera « En attente » jusqu'à l'approbation de sa dépense."
              : 'Le bien apparaîtra dans le patrimoine avec son origine.'
        }
        submit="Enregistrer le bien"
        busy={sending}
        testId="asset-declare-submit"
      />
    </form>
  )
}
