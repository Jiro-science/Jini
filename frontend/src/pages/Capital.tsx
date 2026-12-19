import { useCallback, useEffect, useState, type FormEvent } from 'react'

import {
  fetchPrograms,
  inviteShareholder,
  type RoundItem,
  fetchDecisions,
  type DecisionItem,
  actOnMovement,
  ApiError,
  changeReport,
  commitImport,
  previewImport,
  previewWorkbook,
  type WorkbookPreviewData,
  uploadFile,
  type ImportRow,
  fetchCapitalReports,
  postReportMessage,
  reportLine,
  verifyLine,
  type CapitalReport,
  fetchAccount,
  fetchCapital,
  fetchCapitalPeople,
  NotSignedInError,
  proposeMovement,
  registerShareholder,
  type CapitalPerson,
  type CapitalView,
} from '../api'
import CapitalCharts from '../components/CapitalCharts'
import RegisterExport from '../components/RegisterExport'
import WorkbookPreview from '../components/WorkbookPreview'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import KeyFigure from '../components/KeyFigure'
import PageHeader from '../components/PageHeader'
import { formatXaf } from '../format'

// Capital (#84, SPEC §5.2, §6.B) : répartition calculée sur les mouvements effectifs, registre
// des mouvements et leur circuit (proposition par la finance, validation par le Président,
// opposition des fondateurs pendant le délai). Le serveur décide de tout ; l'interface ne fait
// qu'afficher ce qu'il autorise.

const TYPES: Record<string, string> = {
  subscription: 'Souscription',
  capital_payment: 'Libération',
  share_transfer: 'Cession',
  cash_contribution: 'Apport en numéraire',
  in_kind_contribution: 'Apport en nature',
  correction: 'Correction',
}

const STATUSES: Record<string, string> = {
  proposed: 'Proposé',
  validated: "Validé, délai d'opposition en cours",
  suspended: 'Suspendu (opposition)',
  rejected: 'Refusé',
  effective: 'Effectif',
}

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const DAY = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeZone: 'UTC' })

function xaf(value: string | null): string {
  return value === null ? '—' : formatXaf(value)
}

function day(value: string | null): string {
  return value ? DAY.format(new Date(`${value}T00:00:00Z`)) : '—'
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'shareholder_exists') return 'Cette personne est déjà actionnaire.'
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
        />
      )}
      {paid !== null && (
        <KeyFigure
          icon="check"
          tone="ok"
          label={`Libéré${scope}`}
          value={formatXaf(paid)}
          note={subscribed ? `${Math.round((paid * 100) / subscribed)} % du souscrit` : undefined}
        />
      )}
      {remaining !== null && remaining > 0 && (
        <KeyFigure
          icon="clock"
          tone="attente"
          label={`Reste à libérer${scope}`}
          value={formatXaf(remaining)}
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

export default function Capital() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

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
  const names = new Map(view.positions.map((p) => [p.shareholder_id, p.name]))
  return (
    <main className="page">
      <PageHeader
        title="Capital"
        help={<Help section="capital" />}
        lead={`${XAF.format(view.total_shares)} actions effectives.`}
        action={
          permissions.includes('capital.propose') && (
            <NewItem label="Proposer un mouvement" testId="movement-new" failure={failure}>
              {(closing) => (
                <ProposeForm
                  positions={view.positions}
                  onSubmit={closing((movement: Parameters<typeof proposeMovement>[0]) =>
                    run(() => proposeMovement(movement)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
      <Figures view={view} />
      {failure && (
        <p role="alert" data-testid="capital-error">
          {failure}
        </p>
      )}
      <h2>Répartition</h2>
      <p>
        Seuls les mouvements effectifs comptent (après la validation et un délai d'opposition de{' '}
        {view.objection_days} jours).
      </p>
      <CapitalCharts view={view} />
      <div className="table-wrap">
        <table className="table" data-testid="capital-positions">
          <thead>
            <tr>
              <th>Actionnaire</th>
              <th className="number">Actions</th>
              <th className="number">Part</th>
              <th className="number">Souscrit</th>
              <th className="number">Libéré</th>
              <th className="number">Reste à libérer</th>
              <th>Échéance</th>
            </tr>
          </thead>
          <tbody>
            {view.positions.map((p) => (
              <tr
                key={p.shareholder_id}
                data-testid="capital-position"
                data-mine={p.shareholder_id === view.my_shareholder_id}
              >
                <td>{p.name}</td>
                <td className="number">{XAF.format(p.shares)}</td>
                <td className="number">{p.percent.replace('.', ',')} %</td>
                <td className="number">{xaf(p.subscribed_xaf)}</td>
                <td className="number">{xaf(p.paid_xaf)}</td>
                <td className="number">{xaf(p.remaining_xaf)}</td>
                <td>{day(p.next_due)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2>{view.detail ? 'Registre des mouvements' : 'Mes mouvements'}</h2>
      {view.movements.length === 0 && <p>Aucun mouvement.</p>}
      <ul className="list movements" data-testid="capital-movements">
        {view.movements.map((m) => (
          <li key={m.id} data-testid="capital-movement" data-status={m.status}>
            <div>
              <strong>{TYPES[m.type] ?? m.type}</strong> · {names.get(m.shareholder_id) ?? ''} ·{' '}
              {XAF.format(m.shares)} actions · {xaf(m.amount_xaf)}
              {m.currency === 'EUR' && ` (${m.amount_original} EUR)`} · {day(m.occurred_on)}
              <br />
              <small>
                {STATUSES[m.status] ?? m.status}
                {m.blocked && ', bloqué : personne ne peut le valider, les fondateurs sont alertés'}
                {' · '}
                {m.rationale}
              </small>
            </div>
            {m.can_validate && (
              <>
                <button
                  type="button"
                  className="button"
                  onClick={() => void run(() => actOnMovement(m.id, 'validate'))}
                  data-testid="movement-validate"
                >
                  Valider
                </button>
                <ReasonAction
                  label="Refuser"
                  onSubmit={(reason) => run(() => actOnMovement(m.id, 'reject', reason))}
                />
              </>
            )}
            {m.can_oppose && (
              <ReasonAction
                label="S'opposer"
                onSubmit={(reason) => run(() => actOnMovement(m.id, 'oppose', reason))}
              />
            )}
            {m.contested && (
              <span className="badge" data-testid="movement-contested">
                Contestée
              </span>
            )}
            {m.mine && m.status === 'effective' && !m.verified_by_me && (
              <button
                type="button"
                className="button"
                onClick={() => void run(() => verifyLine(m.id))}
                data-testid="movement-verify"
              >
                Je confirme cette ligne
              </button>
            )}
            {m.mine && m.verified_by_me && <small data-testid="movement-verified">Vérifiée</small>}
            {(m.mine || founder) && m.status === 'effective' && (
              <ReportAction
                onSubmit={(kind, reason) => run(() => reportLine(m.id, kind, reason))}
              />
            )}
          </li>
        ))}
      </ul>

      {reports.length > 0 && (
        <section data-testid="capital-reports">
          <h2>Signalements</h2>
          <ul className="list movements">
            {reports.map((r) => (
              <li key={r.id} data-testid="capital-report" data-status={r.status}>
                <div>
                  <strong>{REPORT_KINDS[r.kind] ?? r.kind}</strong> ·{' '}
                  {REPORT_STATUSES[r.status] ?? r.status} · par {r.author} ·{' '}
                  {r.to_decision_register
                    ? 'personne pour le traiter : à porter au registre des décisions'
                    : `traité par ${r.handler ?? ''}`}
                  <br />
                  <small>{r.reason}</small>
                  {r.messages.map((m, i) => (
                    <p key={i}>
                      <small>
                        {m.author} : {m.body}
                      </small>
                    </p>
                  ))}
                </div>
                {r.can_handle && r.status === 'open' && (
                  <button
                    type="button"
                    className="button"
                    onClick={() => void run(() => changeReport(r.id, 'under_review'))}
                  >
                    Prendre en examen
                  </button>
                )}
                {r.can_handle && (
                  <>
                    <ReasonAction
                      label="Résoudre"
                      onSubmit={(reason) => run(() => changeReport(r.id, 'resolved', reason))}
                    />
                    <ReasonAction
                      label="Rejeter"
                      onSubmit={(reason) => run(() => changeReport(r.id, 'rejected', reason))}
                    />
                  </>
                )}
                {(r.status === 'open' || r.status === 'under_review') && (
                  <ReasonAction
                    label="Répondre"
                    onSubmit={(body) => run(() => postReportMessage(r.id, body))}
                  />
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="actions more-actions">
        {permissions.includes('shareholders.register') && (
          <NewItem
            label="Inviter un actionnaire"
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
            label="Inscrire un actionnaire"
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

const REPORT_KINDS: Record<string, string> = {
  dispute: 'Contestation',
  error: 'Erreur',
  omission: 'Oubli',
}

const REPORT_STATUSES: Record<string, string> = {
  open: 'Ouvert',
  under_review: 'En examen',
  resolved: 'Résolu',
  rejected: 'Rejeté',
}

function ReportAction({
  onSubmit,
}: {
  onSubmit: (kind: string, reason: string) => Promise<boolean>
}) {
  const [kind, setKind] = useState('dispute')
  return (
    <span className="reason-action">
      <select
        aria-label="Type de signalement"
        value={kind}
        onChange={(e) => setKind(e.target.value)}
      >
        {Object.entries(REPORT_KINDS).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
      <ReasonAction label="Signaler" onSubmit={(reason) => onSubmit(kind, reason)} />
    </span>
  )
}

function ReasonAction({
  label,
  onSubmit,
}: {
  label: string
  onSubmit: (reason: string) => Promise<boolean>
}) {
  const [reason, setReason] = useState('')
  return (
    <span className="reason-action">
      <input
        aria-label={`Motif : ${label}`}
        placeholder="Motif (obligatoire)"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        maxLength={500}
      />
      <button
        type="button"
        className="button"
        disabled={reason.trim().length < 3}
        onClick={() => void onSubmit(reason).then((ok) => ok && setReason(''))}
      >
        {label}
      </button>
    </span>
  )
}

function ProposeForm({
  positions,
  onSubmit,
}: {
  positions: CapitalView['positions']
  onSubmit: (movement: Record<string, unknown>) => Promise<boolean>
}) {
  const [people, setPeople] = useState<CapitalPerson[]>([])
  const [decisions, setDecisions] = useState<DecisionItem[]>([])
  const [rounds, setRounds] = useState<RoundItem[]>([])
  const [form, setForm] = useState(() => ({
    valuation_decision_id: '',
    approval_decision_id: '',
    funding_round_id: '',
    type: 'subscription',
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
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const body: Record<string, unknown> = {
      type: form.type,
      shareholder_id: form.shareholder_id,
      shares: form.type === 'capital_payment' ? 0 : Number(form.shares),
      currency: form.currency,
      amount_original: form.amount_original || '0',
      occurred_on: form.occurred_on,
      rationale: form.rationale,
    }
    if (form.unit_price) body.unit_price = form.unit_price
    if (form.type === 'subscription' && form.due_date) body.due_date = form.due_date
    if (form.type === 'share_transfer') body.from_shareholder_id = form.from_shareholder_id
    if (form.type === 'in_kind_contribution' && form.valuation_decision_id)
      body.valuation_decision_id = form.valuation_decision_id
    if (form.type === 'share_transfer' && form.approval_decision_id)
      body.approval_decision_id = form.approval_decision_id
    // RG-07, RG-08 : le serveur copie le prix de la levée applicable à l'actionnaire.
    if (form.type === 'subscription' && form.funding_round_id)
      body.funding_round_id = form.funding_round_id
    if (await onSubmit(body)) setForm({ ...form, shares: '', amount_original: '', rationale: '' })
  }

  return (
    <form className="form" onSubmit={submit} data-testid="movement-propose">
      <h2>Proposer un mouvement</h2>
      <label>
        Type
        <select value={form.type} onChange={(e) => set('type')(e.target.value)} name="type">
          {['subscription', 'share_transfer', 'cash_contribution', 'in_kind_contribution'].map(
            (t) => (
              <option key={t} value={t}>
                {TYPES[t]}
              </option>
            ),
          )}
        </select>
      </label>
      <label>
        {form.type === 'share_transfer' ? 'Acquéreur' : 'Actionnaire'}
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
      <button type="submit" className="button">
        Proposer
      </button>
    </form>
  )
}

const TYPE_FROM_IMPORT: Record<string, string> = TYPES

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
          Colonnes reconnues : Actionnaire, Type (souscription, libération, cession, apport en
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
                  Ligne {r.line} · {TYPE_FROM_IMPORT[String(r.values.type)] ?? '?'} ·{' '}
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

// Nouvel actionnaire sans compte : Jini crée le compte et envoie l'invitation ; aucun droit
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
      <h2 style={{ margin: 0 }}>Inviter un nouvel actionnaire</h2>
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
      <h2>Enregistrer un actionnaire</h2>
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
