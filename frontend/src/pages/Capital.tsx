import { useCallback, useEffect, useState, type FormEvent } from 'react'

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
  NotSignedInError,
  proposeMovement,
  registerShareholder,
  type CapitalPerson,
  type CapitalView,
} from '../api'
import { Overview, Phases, Shareholders, Watch, type Stages } from '../components/CapitalDashboard'
import { Movements, Reports } from '../components/CapitalRegister'
import RegisterExport from '../components/RegisterExport'
import TransferForm from '../components/TransferForm'
import WorkbookPreview from '../components/WorkbookPreview'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import KeyFigure from '../components/KeyFigure'
import PageHeader from '../components/PageHeader'
import FileDrop from '../components/FileDrop'
import { formatDay, formatXaf } from '../format'
import { MOVEMENT_TYPES } from '../labels'

// Capital (#84, SPEC §5.2, §6.B) : répartition calculée sur les mouvements effectifs, registre
// des mouvements et leur circuit (proposition par la finance, validation par le Président,
// opposition des fondateurs pendant le délai). Le serveur décide de tout ; l'interface ne fait
// qu'afficher ce qu'il autorise.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'shareholder_exists') return 'Cette personne est déjà associée.'
    if (error.code === 'report_window_closed')
      return 'Délai de 30 jours écoulé : demandez une correction à la finance (circuit du capital).'
    if (error.status === 422) return 'Vérifiez les champs : une valeur est refusée.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte pour ce mouvement.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: CapitalView; permissions: string[]; reports: CapitalReport[] }
  | { type: 'signed-out' }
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
    fetchContributions(controller.signal)
      .then(setStages)
      .catch(() => {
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
      setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([
      fetchCapital(controller.signal),
      fetchAccount(controller.signal),
      fetchCapitalReports(),
    ])
      .then(([view, account, reports]) =>
        setState({ type: 'ready', view, permissions: account.permissions, reports }),
      )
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
        {state.type === 'loading' && <p role="status">Chargement…</p>}
        {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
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
  return (
    <main className="page">
      <PageHeader
        title={registerTitle}
        help={<Help section={view.detail ? 'capital-registre' : 'capital'} />}
        lead="Chaque changement du capital, depuis le début. Rien ne s'efface."
        action={
          permissions.includes('capital.propose') && (
            <div className="actions">
              <NewItem label="Céder des actions" testId="transfer-new" secondary>
                {() => (
                  <TransferForm
                    positions={view.positions}
                    canWrite={canWrite}
                    onDone={() => void load()}
                  />
                )}
              </NewItem>
              <NewItem label="Nouveau mouvement" testId="movement-new" failure={failure}>
                {(closing) => (
                  <ProposeForm
                    view={view}
                    onSubmit={closing((movement: Parameters<typeof proposeMovement>[0]) =>
                      run(() => proposeMovement(movement)),
                    )}
                  />
                )}
              </NewItem>
            </div>
          )
        }
      />
      {failure && (
        <p role="alert" data-testid="capital-error">
          {failure}
        </p>
      )}
      <Movements view={view} founder={founder} canWrite={canWrite} failure={failure} run={run} />

      {reports.length > 0 && <Reports reports={reports} failure={failure} run={run} />}

      <div className="actions more-actions">
        {permissions.includes('shareholders.register') && (
          <NewItem
            label="Inviter un associé"
            testId="shareholder-invite-new"
            failure={failure}
            secondary
          >
            {(closing) => (
              <InviteForm
                onSubmit={closing((body: Parameters<typeof inviteShareholder>[0]) =>
                  run(() => inviteShareholder(body)),
                )}
              />
            )}
          </NewItem>
        )}
        {permissions.includes('shareholders.register') && (
          <NewItem
            label="Inscrire un associé"
            testId="shareholder-register-new"
            failure={failure}
            secondary
          >
            {(closing) => (
              <RegisterForm
                onSubmit={closing((id: string, kind: string) =>
                  run(() => registerShareholder(id, kind)),
                )}
              />
            )}
          </NewItem>
        )}
        {permissions.includes('capital.propose') && (
          <NewItem
            label="Importer depuis Excel"
            testId="register-import"
            failure={failure}
            secondary
          >
            {() => <ImportForm onDone={() => void load()} onError={setFailure} />}
          </NewItem>
        )}
        {permissions.includes('capital.export') && (
          <NewItem
            label="Exporter le registre"
            testId="register-export-open"
            failure={failure}
            secondary
          >
            {() => <RegisterExport />}
          </NewItem>
        )}
      </div>
    </main>
  )
}

function ProposeForm({
  view,
  onSubmit,
}: {
  view: CapitalView
  onSubmit: (movement: Record<string, unknown>) => Promise<boolean>
}) {
  const { positions } = view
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
    occurred_on: new Date().toISOString().slice(0, 10),
    rationale: '',
  }))

  useEffect(() => {
    fetchCapitalPeople()
      .then(setPeople)
      .catch(() => setPeople([]))
    // Apport en nature : la décision qui constate l'accord sur la valeur (§6.B).
    fetchDecisions()
      .then((all) => setDecisions(all.filter((d) => d.effective)))
      .catch(() => setDecisions([]))
    fetchPrograms()
      .then((view) => setRounds(view.rounds))
      .catch(() => setRounds([]))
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
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const body: Record<string, unknown> = {
      type: form.type,
      shareholder_id: form.shareholder_id,
      shares: payment ? 0 : Number(form.shares),
      currency: form.currency,
      amount_original: form.amount_original || '0',
      occurred_on: form.occurred_on,
      rationale: form.rationale,
    }
    if (payment) body.subscription_id = form.subscription_id
    if (form.unit_price && !payment) body.unit_price = form.unit_price
    if (form.type === 'subscription' && form.due_date) body.due_date = form.due_date
    if (form.type === 'share_transfer') body.from_shareholder_id = form.from_shareholder_id
    if (form.type === 'in_kind_contribution' && form.valuation_decision_id)
      body.valuation_decision_id = form.valuation_decision_id
    if (form.type === 'share_transfer' && form.approval_decision_id)
      body.approval_decision_id = form.approval_decision_id
    // RG-07, RG-08 : le serveur copie le prix de la levée applicable à l'associé.
    if (form.type === 'subscription' && form.funding_round_id)
      body.funding_round_id = form.funding_round_id
    if (files.length > 0)
      body.file_ids = await Promise.all(files.map(async (f) => (await uploadFile(f)).id))
    if (await onSubmit(body)) setForm({ ...form, shares: '', amount_original: '', rationale: '' })
  }

  return (
    <form className="form" onSubmit={submit} data-testid="movement-propose">
      <h2>Proposer un mouvement</h2>
      <label>
        Type
        <select value={form.type} onChange={(e) => set('type')(e.target.value)} name="type">
          {[
            'subscription',
            'capital_payment',
            'share_transfer',
            'cash_contribution',
            'in_kind_contribution',
          ].map((t) => (
            <option key={t} value={t}>
              {MOVEMENT_TYPES[t]}
            </option>
          ))}
        </select>
      </label>
      <label>
        {form.type === 'share_transfer' ? 'Acquéreur' : 'Associé'}
        <select
          required
          value={form.shareholder_id}
          onChange={(e) => set('shareholder_id')(e.target.value)}
          name="shareholder_id"
        >
          <option value="">—</option>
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
            <option value="">—</option>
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
          Levée (prix de référence, RG-08)
          <select
            value={form.funding_round_id}
            onChange={(e) => set('funding_round_id')(e.target.value)}
            name="funding_round_id"
          >
            <option value="">Aucune</option>
            {rounds.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} · {r.reference_price} XAF
                {r.founder_price ? ` (fondateurs : ${r.founder_price})` : ''}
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
                {d.title} ({d.decided_on})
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
                {d.title} ({d.decided_on})
              </option>
            ))}
          </select>
          <small>
            La méthode de valorisation est un paramètre statutaire : accord unanime (décision liée)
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
      {!payment && (
        <>
          <label>
            Nombre d'actions
            <input
              required
              type="number"
              min={1}
              value={form.shares}
              onChange={(e) => set('shares')(e.target.value)}
              name="shares"
            />
          </label>
          <label>
            Prix unitaire
            <input
              inputMode="decimal"
              value={form.unit_price}
              onChange={(e) => set('unit_price')(e.target.value)}
              name="unit_price"
            />
          </label>
        </>
      )}
      <label>
        Montant
        <input
          required
          inputMode="decimal"
          value={form.amount_original}
          onChange={(e) => set('amount_original')(e.target.value)}
          name="amount_original"
        />
      </label>
      <label>
        Devise
        <select value={form.currency} onChange={(e) => set('currency')(e.target.value)}>
          <option value="XAF">XAF</option>
          <option value="EUR">EUR (655,957 XAF)</option>
        </select>
      </label>
      {form.type === 'subscription' && (
        <label>
          Échéance de libération
          <input
            type="date"
            value={form.due_date}
            onChange={(e) => set('due_date')(e.target.value)}
          />
        </label>
      )}
      <label>
        Date
        <input
          required
          type="date"
          value={form.occurred_on}
          onChange={(e) => set('occurred_on')(e.target.value)}
        />
      </label>
      <label>
        Pourquoi
        <input
          required
          minLength={3}
          maxLength={500}
          value={form.rationale}
          onChange={(e) => set('rationale')(e.target.value)}
          name="rationale"
        />
      </label>
      <FileDrop
        label="Justificatif (avis de virement, reçu)"
        onFiles={setFiles}
        testId="movement-files"
      />
      <button type="submit" className="button">
        Proposer
      </button>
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
        onError(preview.problems.join(' ; '))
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
      setResult(`${created} mouvement(s) proposé(s) : ils suivent le circuit de validation.`)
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
          Colonnes reconnues : Associé, Type (souscription, libération, cession, apport en
          numéraire, apport en nature), Date, Nombre d'actions, Prix unitaire, Montant, Devise,
          Échéance, Cédant, Pourquoi. Les lignes retenues deviennent des propositions.
        </small>
      </p>
      <input
        type="file"
        accept=".xlsx"
        onChange={(e) => void choose(e.currentTarget.files?.[0])}
        data-testid="import-input"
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
                {r.problems.length > 0 && <small> : {r.problems.join(', ')}</small>}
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
      )}
      {result && <p data-testid="import-result">{result}</p>}
    </section>
  )
}

// Nouvel associé sans compte : Jini crée le compte et envoie l'invitation ; aucun droit
// n'est donné tant qu'une décision ou des actions effectives ne le prévoient pas.
function InviteForm({
  onSubmit,
}: {
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [form, setForm] = useState({
    given_name: '',
    family_name: '',
    email: '',
    kind: 'external_shareholder',
  })
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value })
  return (
    <form
      className="form"
      data-testid="shareholder-invite"
      onSubmit={(event) => {
        event.preventDefault()
        void onSubmit(form).then((ok) => {
          if (ok) setForm({ ...form, given_name: '', family_name: '', email: '' })
        })
      }}
    >
      <h2 style={{ margin: 0 }}>Inviter un nouvel associé</h2>
      <label>
        Prénom
        <input
          name="given_name"
          required
          value={form.given_name}
          onChange={(e) => set('given_name')(e.target.value)}
        />
      </label>
      <label>
        Nom
        <input
          name="family_name"
          required
          value={form.family_name}
          onChange={(e) => set('family_name')(e.target.value)}
        />
      </label>
      <label>
        Adresse mail
        <input
          name="email"
          type="email"
          required
          value={form.email}
          onChange={(e) => set('email')(e.target.value)}
        />
      </label>
      <label>
        Type
        <select name="kind" value={form.kind} onChange={(e) => set('kind')(e.target.value)}>
          <option value="external_shareholder">Associé extérieur</option>
          <option value="founder">Fondateur</option>
        </select>
      </label>
      <button type="submit" className="button" data-testid="shareholder-invite-submit">
        Inviter
      </button>
    </form>
  )
}

function RegisterForm({ onSubmit }: { onSubmit: (id: string, kind: string) => Promise<boolean> }) {
  const [people, setPeople] = useState<CapitalPerson[]>([])
  const [userId, setUserId] = useState('')
  const [kind, setKind] = useState('external_shareholder')

  useEffect(() => {
    fetchCapitalPeople()
      .then(setPeople)
      .catch(() => setPeople([]))
  }, [])

  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault()
        void onSubmit(userId, kind).then((ok) => ok && setUserId(''))
      }}
      data-testid="shareholder-register"
    >
      <h2>Enregistrer un associé</h2>
      <label>
        Personne
        <select required value={userId} onChange={(e) => setUserId(e.target.value)}>
          <option value="">—</option>
          {people
            .filter((p) => !p.shareholder_id)
            .map((p) => (
              <option key={p.user_id} value={p.user_id}>
                {p.name}
              </option>
            ))}
        </select>
      </label>
      <label>
        Type
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="founder">Fondateur</option>
          <option value="external_shareholder">Associé extérieur</option>
        </select>
      </label>
      <button type="submit" className="button">
        Enregistrer
      </button>
    </form>
  )
}
