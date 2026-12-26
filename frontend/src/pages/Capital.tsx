import { lazy, Suspense, useCallback, useEffect, useState, type FormEvent } from 'react'

import {
  fetchPrograms,
  inviteShareholder,
  type RoundItem,
  fetchDecisions,
  type DecisionItem,
  ApiError,
  commitImport,
  previewImport,
  previewWorkbook,
  type WorkbookPreviewData,
  uploadFile,
  type ImportRow,
  fetchCapitalReports,
  type CapitalReport,
  fetchAccount,
  fetchCapital,
  fetchContributions,
  fetchCapitalPeople,
  proposeMovement,
  registerShareholder,
  type CapitalPerson,
  type CapitalView,
  unavailable,
} from '../api'
import { Overview, Phases, Shareholders, Watch, type Stages } from '../components/CapitalDashboard'
import { Movements, Reports } from '../components/CapitalRegister'
import RegisterExport from '../components/RegisterExport'
import { AmountField, Choice, DateField, FormFoot, Optional, Why } from '../components/Fields'
import NewItem, { MoreActions } from '../components/NewItem'
import { uploadAll, uploadFailure } from '../uploads'
import Help from '../components/Help'
import KeyFigure from '../components/KeyFigure'
import PageHeader from '../components/PageHeader'
import FileDrop from '../components/FileDrop'
import { amountOf, formatDay, formatXaf, groupDigits, isoToday, sharesTotal } from '../format'
import { MOVEMENT_TYPES } from '../labels'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Seulement quand on cède des actions ou qu'on importe un classeur.
const TransferForm = lazy(() => import('../components/TransferForm'))
const WorkbookPreview = lazy(() => import('../components/WorkbookPreview'))

// Capital (#84, SPEC §5.2, §6.B) : répartition calculée sur les mouvements effectifs, registre
// des mouvements et leur circuit (proposition par la finance, validation par le Président,
// opposition des fondateurs pendant le délai). Le serveur décide de tout ; l'interface ne fait
// qu'afficher ce qu'il autorise.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.code === 'shareholder_exists') return 'Cette personne est déjà associée.'
    if (error.code === 'report_window_closed')
      return 'Délai de 30 jours écoulé : demandez une correction à la finance (circuit du capital).'
    if (error.code?.startsWith('movement_') && error.reason) return error.reason
    if (error.status === 422) return 'Vérifiez les champs : une valeur est refusée.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte pour ce mouvement.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: CapitalView; permissions: string[]; reports: CapitalReport[] }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

function Figures({ view }: { view: CapitalView }) {
  const sum = (key: 'subscribed_xaf' | 'paid_xaf' | 'remaining_xaf') => {
    const known = view.positions.map((p) => p[key]).filter((value) => value !== null)
    return known.length > 0 ? known.reduce((total, value) => total + Number(value), 0) : null
  }
  const subscribed = sum('subscribed_xaf')
  const paid = sum('paid_xaf')
  const remaining = sum('remaining_xaf')
  const mine = view.positions.find((p) => p.shareholder_id === view.my_shareholder_id)
  // Un associé extérieur ne voit que ses propres montants : le libellé le dit.
  const scope = view.detail ? '' : ', vos actions'
  return (
    <div className="key-figures" data-testid="capital-figures">
      {subscribed !== null && (
        <KeyFigure
          icon="capital"
          tone="info"
          label={`Souscrit${scope}`}
          value={formatXaf(subscribed)}
          note="le montant promis"
        />
      )}
      {paid !== null && (
        <KeyFigure
          icon="check"
          tone="ok"
          label={`Libéré${scope}`}
          value={formatXaf(paid)}
          note={subscribed ? `${Math.round((paid * 100) / subscribed)} % déjà versé` : undefined}
        />
      )}
      {remaining !== null && remaining > 0 && (
        <KeyFigure
          icon="clock"
          tone="attente"
          label={`Reste à libérer${scope}`}
          value={formatXaf(remaining)}
          note="pas encore versé"
        />
      )}
      {view.detail && !mine && (
        <KeyFigure
          icon="directory"
          tone="info"
          label="Actionnaires"
          value={XAF.format(view.positions.filter((p) => p.shares > 0).length)}
          note={`${XAF.format(view.total_shares)} actions au total`}
        />
      )}
      {mine && (
        <KeyFigure
          icon="account"
          tone="info"
          label="Vos actions"
          value={XAF.format(mine.shares)}
          note={`${mine.percent.replace('.', ',')} % du capital`}
        />
      )}
    </div>
  )
}

/** `register` : la page du registre des mouvements, outil de travail de la finance et du Président. */
export default function Capital({ part = 'dashboard' }: { part?: 'dashboard' | 'register' }) {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [stages, setStages] = useState<Stages>(null)
  const [peopleSort, setPeopleSort] = useState('share')
  const [phaseSort, setPhaseSort] = useState('recent')

  // Les apports se relisent après chaque geste sur le capital (la vue change).
  const version = state.type === 'ready' ? state.view : null
  useEffect(() => {
    if (!version) return
    const controller = new AbortController()
    show(() => fetchContributions(controller.signal), setStages).catch(() => {
      if (!controller.signal.aborted) setStages(null)
    })
    return () => controller.abort()
  }, [version])

  const load = useCallback(async () => {
    try {
      const [view, account, reports] = await Promise.all([
        fetchCapital(),
        fetchAccount(),
        fetchCapitalReports(),
      ])
      setState({ type: 'ready', view, permissions: account.permissions, reports })
    } catch (error) {
      setState(unavailable(error))
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    show(
      () =>
        Promise.all([
          fetchCapital(controller.signal),
          fetchAccount(controller.signal),
          fetchCapitalReports(),
        ]),
      ([view, account, reports]) =>
        setState({ type: 'ready', view, permissions: account.permissions, reports }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setState(unavailable(error))
    })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      await load()
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  if (state.type !== 'ready')
    return (
      <main className="page">
        <PageHeader title="Capital" help={<Help section="capital" />} />
        {state.type === 'loading' && <Waiting />}
        {state.type === 'signed-out' && <SignedOut />}
        {state.type === 'forbidden' && <p role="alert">Le capital ne vous est pas ouvert.</p>}
        {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      </main>
    )

  const { view, permissions, reports } = state
  const founder = permissions.includes('capital.oppose')
  const canWrite = permissions.includes('templates.use')
  const registerTitle = view.detail ? 'Registre des mouvements' : 'Mes mouvements'
  if (part === 'dashboard') {
    const pending = view.movements.filter(
      (m) => m.status === 'proposed' || m.status === 'validated' || m.contested,
    ).length
    return (
      <main className="page">
        <PageHeader
          title="Capital"
          help={<Help section="capital" />}
          lead={`${XAF.format(view.total_shares)} actions effectives.`}
          action={
            <a className="button secondary" href="/capital/registre" data-testid="register-link">
              {registerTitle}
              {pending > 0 && ` (${pending} en cours)`}
            </a>
          }
        />
        <Figures view={view} />
        <Watch
          view={view}
          stages={stages}
          onOwed={() => {
            setPeopleSort('left')
            document.getElementById('actionnaires')?.scrollIntoView({ behavior: 'smooth' })
          }}
          onUnproven={() => {
            setPhaseSort('missing')
            document.getElementById('phases')?.scrollIntoView({ behavior: 'smooth' })
          }}
        />
        <Overview view={view} />
        <p className="discreet">
          Un mouvement compte une fois validé, après {view.objection_days} jours sans opposition.
        </p>
        <Shareholders view={view} stages={stages} sort={peopleSort} onSort={setPeopleSort} />
        <Phases stages={stages} sort={phaseSort} onSort={setPhaseSort} />
      </main>
    )
  }
  const more: Parameters<typeof MoreActions>[0]['items'] = []
  if (permissions.includes('shareholders.register'))
    more.push({
      label: 'Ajouter un associé',
      testId: 'shareholder-add',
      form: (closing) => (
        <ShareholderForm
          onInvite={closing((body: Parameters<typeof inviteShareholder>[0]) =>
            run(() => inviteShareholder(body)),
          )}
          onRegister={closing((id: string, kind: string) =>
            run(() => registerShareholder(id, kind)),
          )}
        />
      ),
    })
  if (permissions.includes('capital.propose'))
    more.push({
      label: 'Importer depuis Excel',
      testId: 'register-import',
      form: () => <ImportForm onDone={() => void load()} onError={setFailure} />,
    })
  if (permissions.includes('capital.export'))
    more.push({
      label: 'Exporter le registre',
      testId: 'register-export-open',
      form: () => <RegisterExport />,
    })
  return (
    <main className="page">
      <PageHeader
        title={registerTitle}
        help={<Help section={view.detail ? 'capital-registre' : 'capital'} />}
        lead="Chaque changement du capital, depuis le début. Rien ne s'efface."
        action={
          <div className="actions">
            <MoreActions testId="register-more" failure={failure} items={more} />
            {permissions.includes('capital.propose') && (
              <>
                <NewItem label="Céder des actions" testId="transfer-new" secondary>
                  {() => (
                    <Suspense fallback={<Waiting />}>
                      <TransferForm
                        positions={view.positions}
                        canWrite={canWrite}
                        onDone={() => void load()}
                      />
                    </Suspense>
                  )}
                </NewItem>
                <NewItem
                  label="Nouveau mouvement"
                  testId="movement-new"
                  done="Le mouvement est enregistré. Il attend maintenant sa validation."
                  failure={failure}
                >
                  {(closing) => (
                    <ProposeForm
                      view={view}
                      onSubmit={closing((movement: Parameters<typeof proposeMovement>[0]) =>
                        run(() => proposeMovement(movement)),
                      )}
                    />
                  )}
                </NewItem>
              </>
            )}
          </div>
        }
      />
      {failure && (
        <p role="alert" data-testid="capital-error">
          {failure}
        </p>
      )}
      <Movements view={view} founder={founder} canWrite={canWrite} failure={failure} run={run} />

      {reports.length > 0 && <Reports reports={reports} failure={failure} run={run} />}
    </main>
  )
}

/** « 1 250 000,50 » tel que l'API l'attend. */
const plain = (text: string) => text.replace(/\s/g, '').replace(',', '.')

function ProposeForm({
  view,
  onSubmit,
}: {
  view: CapitalView
  onSubmit: (movement: Record<string, unknown>) => Promise<boolean>
}) {
  const { positions } = view
  const [unsent, setUnsent] = useState<string | null>(null)
  const [files, setFiles] = useState<File[]>([])
  const [people, setPeople] = useState<CapitalPerson[]>([])
  const [decisions, setDecisions] = useState<DecisionItem[]>([])
  const [rounds, setRounds] = useState<RoundItem[]>([])
  const [form, setForm] = useState(() => ({
    valuation_decision_id: '',
    approval_decision_id: '',
    funding_round_id: '',
    type: 'subscription',
    subscription_id: '',
    shareholder_id: '',
    from_shareholder_id: '',
    shares: '',
    unit_price: '',
    currency: 'XAF',
    amount_original: '',
    due_date: '',
    occurred_on: isoToday(),
    rationale: '',
  }))

  useEffect(() => {
    show(() => fetchCapitalPeople(), setPeople).catch(() => setPeople([]))
    // Apport en nature : la décision qui constate l'accord sur la valeur (§6.B).
    fetchDecisions()
      .then((all) => setDecisions(all.filter((d) => d.effective)))
      .catch(() => setDecisions([]))
    show(
      () => fetchPrograms(),
      (view) => setRounds(view.rounds),
    ).catch(() => setRounds([]))
  }, [])

  const shareholders = people.filter((p) => p.shareholder_id)
  const payment = form.type === 'capital_payment'
  // Un versement règle un engagement en vigueur de cette personne.
  const promises = view.movements.filter(
    (m) =>
      m.type === 'subscription' &&
      m.status === 'effective' &&
      m.shareholder_id === form.shareholder_id,
  )
  // RG-07, RG-08 : une levée donne le prix, en XAF ; le serveur le vérifie.
  const round =
    form.type === 'subscription' ? rounds.find((r) => r.id === form.funding_round_id) : undefined
  const founder = people.find((p) => p.shareholder_id === form.shareholder_id)?.kind === 'founder'
  const price = payment
    ? ''
    : round
      ? String(Number((founder && round.founder_price) || round.reference_price))
      : form.unit_price
  const currency = round ? 'XAF' : form.currency
  // RG-47 : avec un prix, le montant est calculé et ne se saisit pas.
  const unit = amountOf(price)
  const total = unit === null ? null : sharesTotal(amountOf(form.shares) ?? 0, unit)
  const amount =
    total === null ? form.amount_original : groupDigits(String(total).replace('.', ','))
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const body: Record<string, unknown> = {
      type: form.type,
      shareholder_id: form.shareholder_id,
      shares: payment ? 0 : (amountOf(form.shares) ?? 0),
      currency,
      amount_original: plain(amount) || '0',
      occurred_on: form.occurred_on,
      rationale: form.rationale,
    }
    if (payment) body.subscription_id = form.subscription_id
    if (unit !== null) body.unit_price = plain(price)
    if (form.type === 'subscription' && form.due_date) body.due_date = form.due_date
    if (form.type === 'share_transfer') body.from_shareholder_id = form.from_shareholder_id
    if (form.type === 'in_kind_contribution' && form.valuation_decision_id)
      body.valuation_decision_id = form.valuation_decision_id
    if (form.type === 'share_transfer' && form.approval_decision_id)
      body.approval_decision_id = form.approval_decision_id
    // RG-07, RG-08 : le serveur copie le prix de la levée applicable à l'associé.
    if (form.type === 'subscription' && form.funding_round_id)
      body.funding_round_id = form.funding_round_id
    setUnsent(null)
    try {
      if (files.length > 0) body.file_ids = await uploadAll(files)
    } catch (error) {
      setUnsent(uploadFailure(error))
      return
    }
    if (await onSubmit(body)) setForm({ ...form, shares: '', amount_original: '', rationale: '' })
  }

  return (
    <form className="form" onSubmit={submit} data-testid="movement-propose">
      <h2>Nouveau mouvement</h2>
      {unsent && (
        <p role="alert" className="notice">
          {unsent}
        </p>
      )}
      <Choice
        legend="Type"
        name="type"
        value={form.type}
        onChange={set('type')}
        options={[
          'subscription',
          'capital_payment',
          'share_transfer',
          'cash_contribution',
          'in_kind_contribution',
        ].map((t) => ({ value: t, label: MOVEMENT_TYPES[t] ?? t }))}
      />
      <AmountField
        label={payment ? 'Montant versé' : 'Montant'}
        name="amount_original"
        value={amount}
        onChange={set('amount_original')}
        readOnly={total !== null}
        hint={total !== null && "Calculé : nombre d'actions × prix"}
        currency={currency}
        {...(!round && { onCurrency: set('currency') })}
      />
      {!payment && (
        <div className="field-row">
          <label>
            Nombre d'actions
            <input
              required
              inputMode="numeric"
              pattern="[0-9 ]*[1-9][0-9 ]*"
              title="Un nombre d'actions, au moins 1"
              value={form.shares}
              onChange={(e) => set('shares')(e.target.value)}
              name="shares"
            />
          </label>
          <label>
            Prix par action (facultatif)
            <input
              inputMode="decimal"
              pattern="[0-9 ]+([.,][0-9]{1,2})?"
              title="Un montant, par exemple 10 000"
              readOnly={round !== undefined}
              value={round ? groupDigits(price.replace('.', ',')) : form.unit_price}
              onChange={(e) => set('unit_price')(e.target.value)}
              name="unit_price"
            />
          </label>
        </div>
      )}
      <label>
        {form.type === 'share_transfer' ? 'Acquéreur' : 'Associé'}
        <select
          required
          value={form.shareholder_id}
          onChange={(e) => set('shareholder_id')(e.target.value)}
          name="shareholder_id"
        >
          <option value="">Choisir…</option>
          {shareholders.map((p) => (
            <option key={p.shareholder_id} value={p.shareholder_id ?? ''}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      {form.type === 'share_transfer' && (
        <label>
          Cédant
          <select
            required
            value={form.from_shareholder_id}
            onChange={(e) => set('from_shareholder_id')(e.target.value)}
          >
            <option value="">Choisir…</option>
            {positions.map((p) => (
              <option key={p.shareholder_id} value={p.shareholder_id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {form.type === 'subscription' && rounds.length > 0 && (
        <label>
          Levée (donne le prix de référence)
          <select
            value={form.funding_round_id}
            onChange={(e) => set('funding_round_id')(e.target.value)}
            name="funding_round_id"
          >
            <option value="">Aucune</option>
            {rounds.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} · {r.reference_price} XAF
                {r.founder_price ? ` (fondateurs : ${r.founder_price})` : ''}
              </option>
            ))}
          </select>
        </label>
      )}
      {form.type === 'share_transfer' && (
        <label>
          Décision d'agrément ou d'accord (si les statuts l'exigent)
          <select
            value={form.approval_decision_id}
            onChange={(e) => set('approval_decision_id')(e.target.value)}
            name="approval_decision_id"
          >
            <option value="">Aucune (cession libre)</option>
            {decisions.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title} ({formatDay(d.decided_on)})
              </option>
            ))}
          </select>
        </label>
      )}
      {form.type === 'in_kind_contribution' && (
        <label>
          Décision qui fixe la valeur de l'apport
          <select
            value={form.valuation_decision_id}
            onChange={(e) => set('valuation_decision_id')(e.target.value)}
            name="valuation_decision_id"
          >
            <option value="">— (rapport, facture ou devis en justificatif)</option>
            {decisions.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title} ({formatDay(d.decided_on)})
              </option>
            ))}
          </select>
          <small>
            La méthode de valorisation est un paramètre statutaire : accord unanime (décision liée)
            ou rapport, facture ou devis.
          </small>
        </label>
      )}
      {payment && (
        <label>
          Pour quel engagement
          <select
            required
            value={form.subscription_id}
            onChange={(e) => set('subscription_id')(e.target.value)}
            name="subscription_id"
          >
            <option value="">Choisir</option>
            {promises.map((m) => (
              <option key={m.id} value={m.id}>
                {m.shares} actions, {formatXaf(m.amount_xaf)}, le {formatDay(m.occurred_on)}
              </option>
            ))}
          </select>
        </label>
      )}
      <DateField
        label="Date"
        name="occurred_on"
        required
        max={isoToday()}
        value={form.occurred_on}
        onChange={set('occurred_on')}
      />
      <Why
        placeholder="Ex. : souscription de la deuxième levée"
        value={form.rationale}
        onChange={set('rationale')}
      />
      {form.type === 'subscription' && (
        <Optional label="Ajouter une échéance de libération" testId="movement-due">
          <DateField
            label="À libérer avant le"
            name="due_date"
            value={form.due_date}
            onChange={set('due_date')}
          />
        </Optional>
      )}
      <FileDrop
        label="Joindre l'avis de virement ou le reçu"
        files={files}
        multiple
        onFiles={setFiles}
        testId="movement-files"
      />
      <FormFoot
        outcome={`Il comptera une fois validé, après ${view.objection_days} jours sans opposition.`}
        submit="Proposer le mouvement"
        testId="movement-submit"
      />
    </form>
  )
}

function ImportForm({ onDone, onError }: { onDone: () => void; onError: (m: string) => void }) {
  const [fileId, setFileId] = useState<string | null>(null)
  const [rows, setRows] = useState<ImportRow[]>([])
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [result, setResult] = useState<string | null>(null)
  const [workbook, setWorkbook] = useState<{ fileId: string; data: WorkbookPreviewData } | null>(
    null,
  )

  async function choose(file: File | undefined) {
    if (!file) return
    setResult(null)
    try {
      const stored = await uploadFile(file)
      // Deux lectures : le registre (une ligne par mouvement) et le classeur réel (aperçu seul).
      const [registry, real] = await Promise.allSettled([
        previewImport(stored.id),
        previewWorkbook(stored.id),
      ])
      const tables = real.status === 'fulfilled' ? real.value.tables : []
      setWorkbook(real.status === 'fulfilled' ? { fileId: stored.id, data: real.value } : null)
      if (registry.status === 'rejected') {
        if (real.status === 'rejected') throw registry.reason
        setRows([])
        return
      }
      const preview = registry.value
      // Un classeur réel reconnu n'est pas un registre : ses problèmes de format sont attendus.
      const realFound = tables.some((t) => t.kind !== 'other')
      if (preview.problems.length && (preview.rows.length || !realFound))
        onError(preview.problems.join(' ; '))
      setFileId(stored.id)
      setRows(preview.rows)
      setSelected(new Set(preview.rows.filter((r) => r.problems.length === 0).map((r) => r.line)))
    } catch (error) {
      onError(message(error))
    }
  }

  async function submit() {
    if (!fileId) return
    try {
      const { created } = await commitImport(
        fileId,
        [...selected].sort((a, b) => a - b),
      )
      setResult(`${created} mouvement(s) proposé(s) : ils suivent le circuit de validation.`)
      setRows([])
      setFileId(null)
      onDone()
    } catch (error) {
      onError(message(error))
    }
  }

  return (
    <section className="form" data-testid="capital-import">
      <h2>Importer le registre existant (Excel)</h2>
      <p>
        <small>
          Colonnes reconnues : Associé, Type (souscription, libération, cession, apport en
          numéraire, apport en nature), Date, Nombre d'actions, Prix unitaire, Montant, Devise,
          Échéance, Cédant, Pourquoi. Les lignes retenues deviennent des propositions.
        </small>
      </p>
      <FileDrop
        label="Choisir le classeur"
        hint="Excel (.xlsx)"
        accept=".xlsx"
        onFiles={([file]) => void choose(file)}
        testId="import-input"
      />
      {rows.length > 0 && (
        <>
          <ul className="list movements" data-testid="import-rows">
            {rows.map((r) => (
              <li key={r.line} data-testid="import-row" data-ok={r.problems.length === 0}>
                <label>
                  <input
                    type="checkbox"
                    disabled={r.problems.length > 0}
                    checked={selected.has(r.line)}
                    onChange={(e) => {
                      const next = new Set(selected)
                      if (e.target.checked) next.add(r.line)
                      else next.delete(r.line)
                      setSelected(next)
                    }}
                  />{' '}
                  Ligne {r.line} · {MOVEMENT_TYPES[String(r.values.type)] ?? '?'} ·{' '}
                  {String(r.values.amount_original ?? '?')} {String(r.values.currency ?? '')}
                </label>
                {r.problems.length > 0 && <small> : {r.problems.join(', ')}</small>}
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="button"
            disabled={selected.size === 0}
            onClick={() => void submit()}
            data-testid="import-submit"
          >
            Proposer {selected.size} ligne(s)
          </button>
        </>
      )}
      {workbook && (
        <Suspense fallback={<Waiting />}>
          <WorkbookPreview
            key={workbook.fileId}
            fileId={workbook.fileId}
            initial={workbook.data}
            onDone={(text) => {
              setWorkbook(null)
              setResult(text)
              onDone()
            }}
            onError={onError}
          />
        </Suspense>
      )}
      {result && <p data-testid="import-result">{result}</p>}
    </section>
  )
}

// Ajouter un associé : une personne qui a déjà un compte, ou une nouvelle, à qui Jini crée le
// compte et envoie l'invitation. Aucun droit n'est donné tant qu'une décision ou des actions
// effectives ne le prévoient pas.
function ShareholderForm({
  onInvite,
  onRegister,
}: {
  onInvite: (body: Record<string, unknown>) => Promise<boolean>
  onRegister: (id: string, kind: string) => Promise<boolean>
}) {
  const [known, setKnown] = useState('yes')
  const [people, setPeople] = useState<CapitalPerson[]>([])
  const [kind, setKind] = useState('external_shareholder')

  useEffect(() => {
    show(() => fetchCapitalPeople(), setPeople).catch(() => setPeople([]))
  }, [])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const text = (name: string) => String(data.get(name) ?? '').trim()
    if (known === 'yes') void onRegister(text('user_id'), kind)
    else
      void onInvite({
        given_name: text('given_name'),
        family_name: text('family_name'),
        email: text('email'),
        kind,
      })
  }

  return (
    <form className="form" onSubmit={submit} data-testid="shareholder-form">
      <h2>Ajouter un associé</h2>
      <Choice
        legend="Cette personne"
        name="known"
        cards
        value={known}
        onChange={setKnown}
        options={[
          { value: 'yes', label: 'A déjà un compte', help: 'Vous la choisissez dans la liste.' },
          { value: 'no', label: "N'a pas encore de compte", help: 'Elle recevra une invitation.' },
        ]}
      />
      {known === 'yes' ? (
        <label>
          Personne
          <select name="user_id" required defaultValue="">
            <option value="">Choisir…</option>
            {people
              .filter((p) => !p.shareholder_id)
              .map((p) => (
                <option key={p.user_id} value={p.user_id}>
                  {p.name}
                </option>
              ))}
          </select>
        </label>
      ) : (
        <>
          <div className="field-row">
            <label>
              Prénom
              <input name="given_name" required />
            </label>
            <label>
              Nom
              <input name="family_name" required />
            </label>
          </div>
          <label>
            Adresse mail
            <input name="email" type="email" required />
          </label>
        </>
      )}
      <Choice
        legend="Type"
        name="kind"
        value={kind}
        onChange={setKind}
        options={[
          { value: 'external_shareholder', label: 'Associé extérieur' },
          { value: 'founder', label: 'Fondateur' },
        ]}
      />
      <FormFoot
        outcome="Aucun droit n'est donné avant une décision ou des actions effectives."
        submit={known === 'yes' ? "Ajouter l'associé" : "Inviter l'associé"}
        testId="shareholder-submit"
      />
    </form>
  )
}
