import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  cancelPayrollItem,
  depositPayslips,
  exportPayroll,
  fetchPayroll,
  matchPayslips,
  NotSignedInError,
  payrollAction,
  payslipLink,
  previewPayroll,
  uploadFile,
  uploadPatiently,
  type PayrollEmployee,
  type PayrollItemKind,
  type PayrollPreview,
  type PayrollView,
  type StoredFile,
} from '../api'
import Dialog from '../components/Dialog'
import { AmountField, Choice, DateField, FormFoot, Optional } from '../components/Fields'
import FilteredList from '../components/FilteredList'
import FileDrop from '../components/FileDrop'
import Help from '../components/Help'
import PageHeader from '../components/PageHeader'
import ReasonForm from '../components/ReasonForm'
import { RecordRow, RecordSheet } from '../components/Records'
import { MonthPicker } from '../components/Period'
import { formatDay, formatMonth, formatXaf, isoToday, monthAfter, of } from '../format'
import { COMPANY_START } from '../months'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Paie (SPEC §6.J, RG-25 à RG-28, ADR-0048) : Jini prépare le mois, le comptable calcule, chacun
// reçoit sa fiche. Aucun calcul de cotisation ni d'impôt ici. Rien ne s'efface : un élément
// s'annule avec un pourquoi, une fiche se corrige par une rectificative.

const KIND: Record<PayrollItemKind, [string, string]> = {
  bonus: ['Prime', 'Montant (XAF)'],
  advance: ['Avance sur salaire', 'Montant (XAF)'],
  overtime: ['Heures supplémentaires', 'Nombre d’heures'],
  absence: ['Absence', 'Nombre de jours'],
  leave: ['Congé', 'Nombre de jours'],
}
const CONTRACT: Record<string, string> = {
  permanent: 'CDI',
  fixed_term: 'CDD',
  internship: 'Stage',
  other: 'Autre',
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.code === 'conversion_unavailable' || error.code === 'conversion_failed')
      return 'La mise en PDF ne répond pas. Aucune fiche n’a été créée ; réessayez.'
    if (error.status === 415 || error.status === 413)
      return 'Fichier refusé : un Excel (.xlsx) ou un PDF, 20 Mo au plus.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
    if (error.code === 'period_out_of_range')
      return 'La paie va de janvier 2025 à douze mois d’avance.'
    if (error.reason) return error.reason
    if (error.status === 422) return 'Vérifiez les champs, et un pourquoi d’au moins 3 caractères.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

function quantity(kind: PayrollItemKind, value: string): string {
  if (kind === 'bonus' || kind === 'advance') return formatXaf(value)
  const count = Number(value).toLocaleString('fr-FR')
  return kind === 'overtime' ? `${count} h` : `${count} j`
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: PayrollView }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Payroll() {
  const [period, setPeriod] = useState(() => isoToday().slice(0, 7))
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [received, setReceived] = useState<{ id: string; preview: PayrollPreview } | null>(null)
  const [batch, setBatch] = useState<BatchLine[] | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchPayroll(period, controller.signal),
      (view) => setState({ type: 'ready', view }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
      else setState({ type: 'error' })
    })
    return () => controller.abort()
  }, [period])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    setDone(null)
    try {
      await action()
      setState({ type: 'ready', view: await fetchPayroll(period) })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  async function download() {
    setFailure(null)
    try {
      const url = URL.createObjectURL(await exportPayroll(period))
      const link = document.createElement('a')
      link.href = url
      link.download = `paie-${period}.xlsx`
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      setFailure(message(error))
    }
  }

  async function receive([file]: File[]) {
    if (!file) return
    setBusy(true)
    setFailure(null)
    try {
      const stored = await uploadFile(file)
      setReceived({ id: stored.id, preview: await previewPayroll(period, stored.id) })
    } catch (error) {
      setFailure(message(error))
    } finally {
      setBusy(false)
    }
  }

  async function receivePayslips(files: File[]) {
    if (files.length === 0) return
    setBusy(true)
    setFailure(null)
    try {
      const matches = await matchPayslips(files.map((f) => f.name))
      setBatch(files.map((file, i) => ({ file, userId: matches[i]?.user_id ?? '', rationale: '' })))
    } catch (error) {
      setFailure(message(error))
    } finally {
      setBusy(false)
    }
  }

  const view = state.type === 'ready' ? state.view : null
  const opened = view?.employees.find((e) => e.user_id === openId)

  return (
    <main className="page">
      <PageHeader
        title="Paie"
        help={<Help section="paie" />}
        lead="Jini prépare, le comptable calcule, chacun reçoit sa fiche."
        action={
          <MonthPicker
            value={period}
            onChange={setPeriod}
            min={COMPANY_START.slice(0, 7)}
            max={monthAfter(isoToday().slice(0, 7), 12)}
            testId="payroll-month"
          />
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">La paie ne vous est pas ouverte.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && !opened && !received && (
        <p role="alert" className="notice" data-testid="payroll-error">
          {failure}
        </p>
      )}
      {done && (
        <p role="status" className="notice">
          {done}
        </p>
      )}
      {view && (
        <>
          <section className="panel exchange" aria-label="Échange avec le comptable">
            <div>
              <h2>Fichier du comptable</h2>
              <p>
                Donnez-lui le fichier {of(formatMonth(period).toLowerCase())}, puis renvoyez-le ici
                une fois complété.
              </p>
            </div>
            <button
              type="button"
              className="button secondary"
              onClick={() => void download()}
              data-testid="payroll-export"
            >
              Télécharger le fichier
            </button>
            <FileDrop
              label="Envoyer le fichier complété"
              hint="Excel (.xlsx)"
              accept=".xlsx"
              busy={busy}
              onFiles={(files) => void receive(files)}
              testId="payroll-file"
            />
            <FileDrop
              label="Déposer les fiches du mois"
              hint="Plusieurs PDF d'un coup : Jini propose à qui va chaque fiche"
              accept=".pdf"
              busy={busy}
              multiple
              onFiles={(files) => void receivePayslips(files)}
              testId="payroll-batch-files"
            />
          </section>
          <section className="panel">
            <div className="panel-head">
              <h2>{formatMonth(period)}</h2>
              {view.totals.payslips > 0 && (
                <p>
                  {view.totals.payslips} fiche{view.totals.payslips > 1 ? 's' : ''}, net total{' '}
                  <strong>{formatXaf(view.totals.net_xaf)}</strong>
                </p>
              )}
            </div>
            {view.employees.length === 0 && <p>Personne dans l'annuaire pour l'instant.</p>}
            {view.employees.length > 0 && (
              <FilteredList
                rows={view.employees}
                text={(e) => `${e.name} ${e.contract?.job_title ?? ''} ${e.department ?? ''}`}
                placeholder="Chercher une personne"
                all="Tous"
                kinds={['Fiche à venir', 'Contrat à saisir', 'Fiche envoyée'].map((label) => ({
                  key: label,
                  label,
                  keeps: (e: PayrollEmployee) => statusOf(e).label === label,
                }))}
                label="Filtrer par état"
                testId="payroll-filters"
                listTestId="payroll"
              >
                {(e) => (
                  <RecordRow
                    key={e.user_id}
                    testId="payroll-person"
                    title={e.name}
                    note={[e.contract?.job_title, e.department].filter(Boolean).join(', ')}
                    status={statusOf(e)}
                    amount={e.contract && formatXaf(e.contract.base_salary_xaf)}
                    onOpen={() => {
                      setFailure(null)
                      setOpenId(e.user_id)
                    }}
                  />
                )}
              </FilteredList>
            )}
          </section>
        </>
      )}
      {view && opened && (
        <Employee
          key={opened.user_id}
          person={opened}
          view={view}
          period={period}
          run={run}
          failure={failure}
          onFailure={(error) => setFailure(message(error))}
          onClose={() => setOpenId(null)}
        />
      )}
      {view && batch && (
        <BatchWindow
          lines={batch}
          view={view}
          period={period}
          onChange={setBatch}
          onClose={() => setBatch(null)}
          onDone={async (count) => {
            setBatch(null)
            await run(async () => undefined)
            setDone(
              count > 1
                ? `${count} fiches envoyées. Chacun est prévenu par mail.`
                : 'Fiche envoyée. La personne est prévenue par mail.',
            )
          }}
        />
      )}
      {received && (
        <ImportWindow
          preview={received.preview}
          period={period}
          failure={failure}
          onClose={() => setReceived(null)}
          onConfirm={async (rationale) => {
            const count = received.preview.rows.length
            const ok = await run(() =>
              payrollAction('import/commit', { period, file_id: received.id, rationale }),
            )
            if (!ok) return
            setReceived(null)
            setDone(
              count > 1
                ? `${count} fiches créées. Chacun est prévenu par mail.`
                : 'Fiche créée. La personne est prévenue par mail.',
            )
          }}
        />
      )}
    </main>
  )
}

function statusOf(e: PayrollEmployee) {
  if (e.payslips.length > 0) return { label: 'Fiche envoyée', tone: 'ok' }
  if (!e.contract) return { label: 'Contrat à saisir', tone: '' }
  return { label: 'Fiche à venir', tone: 'attente' }
}

function Employee({
  person: e,
  view,
  period,
  run,
  failure,
  onFailure,
  onClose,
}: {
  person: PayrollEmployee
  view: PayrollView
  period: string
  run: (action: () => Promise<unknown>) => Promise<boolean>
  failure: string | null
  onFailure: (error: unknown) => void
  onClose: () => void
}) {
  const [mode, setMode] = useState<'idle' | 'contract' | 'item' | 'deposit'>('idle')
  const [cancelling, setCancelling] = useState<string | null>(null)

  async function send(action: () => Promise<unknown>) {
    if (await run(action)) setMode('idle')
  }

  async function open(id: string) {
    try {
      window.open(await payslipLink(id), '_blank', 'noopener')
    } catch (error) {
      onFailure(error)
    }
  }

  const contract = e.contract
  return (
    <RecordSheet
      testId="payroll-sheet"
      title={e.name}
      amount={contract ? formatXaf(contract.base_salary_xaf) : undefined}
      status={statusOf(e)}
      failure={failure}
      onClose={onClose}
      facts={
        contract
          ? [
              ['Poste', contract.job_title],
              ['Pôle', e.department],
              ['Contrat', CONTRACT[contract.contract_type] ?? contract.contract_type],
              ['Embauche', formatDay(contract.hired_on)],
              ['Fin', contract.ended_on && formatDay(contract.ended_on)],
            ]
          : []
      }
      actions={
        mode === 'idle' ? (
          <div className="actions">
            {contract && (
              <button
                type="button"
                className="button"
                onClick={() => setMode('item')}
                data-testid="payroll-add-item"
              >
                Ajouter un élément
              </button>
            )}
            <button
              type="button"
              className={contract ? 'button secondary' : 'button'}
              onClick={() => setMode('contract')}
              data-testid="payroll-contract"
            >
              {contract ? 'Modifier le contrat' : 'Saisir le contrat'}
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={() => setMode('deposit')}
              data-testid="payroll-deposit"
            >
              Déposer un PDF
            </button>
          </div>
        ) : mode === 'contract' ? (
          <ContractForm
            person={e}
            view={view}
            onCancel={() => setMode('idle')}
            onSubmit={(body) => send(() => payrollAction('contracts', body))}
          />
        ) : mode === 'item' ? (
          <ItemForm
            onCancel={() => setMode('idle')}
            onSubmit={(body) =>
              send(() => payrollAction('items', { ...body, user_id: e.user_id, period }))
            }
          />
        ) : (
          <DepositForm
            exists={e.payslips.length > 0}
            onCancel={() => setMode('idle')}
            onSubmit={(file, rationale) =>
              send(async () => {
                const stored = await uploadFile(file)
                await payrollAction('payslips', {
                  user_id: e.user_id,
                  period,
                  file_id: stored.id,
                  rationale,
                })
              })
            }
          />
        )
      }
    >
      {e.items.length > 0 && (
        <section>
          <h3>{formatMonth(period)}</h3>
          <ul className="lines" data-testid="payroll-items">
            {e.items.map((item) => (
              <li key={item.id}>
                <span>
                  <strong>{KIND[item.kind][0]}</strong>
                  <small>{item.rationale}</small>
                </span>
                <span className="amount">{quantity(item.kind, item.quantity)}</span>
                {cancelling === item.id ? (
                  <ReasonForm
                    label="Pourquoi l'annuler"
                    name="cancel-reason"
                    submit="Annuler l'élément"
                    testId="payroll-cancel-item"
                    onSubmit={(why) => run(() => cancelPayrollItem(item.id, why))}
                    onBack={() => setCancelling(null)}
                  />
                ) : (
                  <button
                    type="button"
                    className="link"
                    onClick={() => setCancelling(item.id)}
                    aria-label={`Annuler : ${KIND[item.kind][0]}`}
                  >
                    Annuler
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {e.payslips.length > 0 && (
        <section>
          <h3>Fiches de paie</h3>
          <ul className="lines">
            {e.payslips.map((p, index) => (
              <li key={p.id}>
                <span>
                  <strong>{index === 0 ? 'Fiche en vigueur' : 'Fiche corrigée depuis'}</strong>
                  <small>{p.rationale ?? `Envoyée le ${formatDay(p.created_at)}`}</small>
                </span>
                <button type="button" className="link" onClick={() => void open(p.id)}>
                  Ouvrir le PDF
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </RecordSheet>
  )
}

function text(data: FormData, name: string): string {
  return String(data.get(name) ?? '').trim()
}

function Buttons({
  label,
  outcome,
  missing,
  onCancel,
}: {
  label: string
  outcome?: string
  missing?: string | false
  onCancel: () => void
}) {
  return (
    <FormFoot submit={label} outcome={outcome} missing={missing}>
      <button type="button" className="button secondary" onClick={onCancel}>
        Revenir
      </button>
    </FormFoot>
  )
}

function ContractForm({
  person,
  view,
  onSubmit,
  onCancel,
}: {
  person: PayrollEmployee
  view: PayrollView
  onSubmit: (body: Record<string, unknown>) => Promise<void>
  onCancel: () => void
}) {
  const c = person.contract
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void onSubmit({
      user_id: person.user_id,
      job_title: text(data, 'job_title'),
      department_id: text(data, 'department_id') || null,
      contract_type: text(data, 'contract_type'),
      hired_on: text(data, 'hired_on'),
      ended_on: text(data, 'ended_on') || null,
      base_salary_xaf: text(data, 'base_salary').replace(/\s/g, ''),
      rationale: text(data, 'rationale'),
    })
  }
  return (
    <form className="form" onSubmit={submit} data-testid="payroll-contract-form">
      <AmountField
        label="Salaire de base, par mois"
        name="base_salary"
        integer
        defaultValue={c ? String(Math.round(Number(c.base_salary_xaf))) : ''}
      />
      <label>
        Poste
        <input
          name="job_title"
          required
          minLength={2}
          maxLength={120}
          placeholder="Ex. : coordinateur des chauffeurs"
          defaultValue={c?.job_title}
        />
      </label>
      <Choice
        legend="Contrat"
        name="contract_type"
        defaultValue={c?.contract_type ?? 'permanent'}
        options={Object.entries(CONTRACT).map(([value, label]) => ({ value, label }))}
      />
      <DateField label="Embauché le" name="hired_on" required defaultValue={c?.hired_on} />
      <label>
        Pôle
        <select name="department_id" defaultValue={c?.department_id ?? ''}>
          <option value="">Aucun</option>
          {view.departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Pourquoi
        <input
          name="rationale"
          required
          minLength={3}
          maxLength={500}
          defaultValue={c ? '' : 'Embauche'}
        />
      </label>
      <Optional
        label="Ajouter une date de fin"
        open={Boolean(c?.ended_on)}
        testId="payroll-contract-end"
      >
        <DateField label="Fin du contrat" name="ended_on" defaultValue={c?.ended_on ?? ''} />
      </Optional>
      <Buttons label="Enregistrer le contrat" onCancel={onCancel} />
    </form>
  )
}

function ItemForm({
  onSubmit,
  onCancel,
}: {
  onSubmit: (body: Record<string, unknown>) => Promise<void>
  onCancel: () => void
}) {
  const [kind, setKind] = useState<PayrollItemKind>('bonus')
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void onSubmit({
      kind,
      quantity: text(data, 'quantity').replace(/\s/g, '').replace(',', '.'),
      rationale: text(data, 'rationale'),
    })
  }
  return (
    <form className="form" onSubmit={submit} data-testid="payroll-item-form">
      <Choice
        legend="Élément"
        name="kind"
        value={kind}
        onChange={(value) => setKind(value as PayrollItemKind)}
        options={Object.entries(KIND).map(([value, [label]]) => ({ value, label }))}
      />
      <AmountField
        key={kind}
        label={KIND[kind][1]}
        name="quantity"
        unit={kind === 'overtime' ? 'h' : kind === 'absence' || kind === 'leave' ? 'j' : undefined}
      />
      <label>
        Pourquoi
        <input name="rationale" required minLength={3} maxLength={500} />
      </label>
      <Buttons
        label="Ajouter l'élément"
        outcome="Il figurera dans le fichier du mois, pour le comptable."
        onCancel={onCancel}
      />
    </form>
  )
}

function DepositForm({
  exists,
  onSubmit,
  onCancel,
}: {
  exists: boolean
  onSubmit: (file: File, rationale: string | null) => Promise<void>
  onCancel: () => void
}) {
  const [file, setFile] = useState<File | null>(null)
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    if (!file) return
    void onSubmit(file, text(data, 'rationale') || null)
  }
  return (
    <form className="form" onSubmit={submit} data-testid="payroll-deposit-form">
      <FileDrop
        label="Choisir la fiche de paie"
        hint="Un PDF"
        accept=".pdf"
        files={file ? [file] : []}
        onFiles={(files) => setFile(files[0] ?? null)}
        testId="payroll-pdf"
      />
      {exists && (
        <label>
          Pourquoi corriger la fiche précédente
          <input name="rationale" required minLength={3} maxLength={500} />
        </label>
      )}
      <Buttons
        label="Envoyer la fiche"
        outcome="La personne sera prévenue par mail."
        missing={!file && 'Joignez la fiche de paie.'}
        onCancel={onCancel}
      />
    </form>
  )
}

function ImportWindow({
  preview,
  period,
  failure,
  onConfirm,
  onClose,
}: {
  preview: PayrollPreview
  period: string
  failure: string | null
  onConfirm: (rationale: string | null) => Promise<void>
  onClose: () => void
}) {
  const [why, setWhy] = useState('')
  const [busy, setBusy] = useState(false)
  const corrects = preview.rows.some((r) => r.rectifies)
  const wrong = preview.rows.filter((r) => r.problems.length > 0).length
  // Les colonnes ajoutées par le comptable, dans l'ordre où elles apparaissent.
  const extra = [...new Set(preview.rows.flatMap((r) => r.lines.map((l) => l.label)))]
  const shown = (value: string | null) => (value === null ? '' : formatXaf(value))

  async function confirm(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    await onConfirm(corrects ? why.trim() : null)
    setBusy(false)
  }

  return (
    <Dialog
      label="Fichier du comptable"
      variant="viewer"
      onClose={onClose}
      testId="payroll-preview"
    >
      <div className="import">
        <h2>Paie {of(formatMonth(period).toLowerCase())}</h2>
        {failure && (
          <p role="alert" className="notice">
            {failure}
          </p>
        )}
        {preview.problem && (
          <p role="alert" className="notice">
            {preview.problem}
          </p>
        )}
        {wrong > 0 && (
          <p role="alert" className="notice">
            {wrong === 1 ? 'Une ligne est à corriger' : `${wrong} lignes sont à corriger`} dans le
            fichier. Corrigez, puis renvoyez-le.
          </p>
        )}
        {preview.absent.length > 0 && (
          <p className="notice info">
            Absent du fichier : {preview.absent.join(', ')}. Aucune fiche ne sera créée pour{' '}
            {preview.absent.length > 1 ? 'ces personnes' : 'cette personne'}.
          </p>
        )}
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Personne</th>
                <th className="number">Brut</th>
                {extra.map((label) => (
                  <th key={label} className="number">
                    {label}
                  </th>
                ))}
                <th className="number">Retenues</th>
                <th className="number">Net à payer</th>
              </tr>
            </thead>
            <tbody>
              {preview.rows.map((r) => (
                <tr key={r.line} data-testid="payroll-row">
                  <td>
                    <strong>{r.name || `Ligne ${r.line}`}</strong>
                    {r.problems.map((p) => (
                      <small key={p} className="problem">
                        {p}
                      </small>
                    ))}
                    {r.rectifies && r.problems.length === 0 && <small>Fiche rectificative</small>}
                  </td>
                  <td className="number">{shown(r.gross)}</td>
                  {extra.map((label) => (
                    <td key={label} className="number">
                      {shown(r.lines.find((l) => l.label === label)?.amount ?? null)}
                    </td>
                  ))}
                  <td className="number">{shown(r.deductions)}</td>
                  <td className="number">
                    <strong>{shown(r.net)}</strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {preview.ready && (
          <form className="form" onSubmit={(e) => void confirm(e)}>
            {corrects && (
              <label>
                Pourquoi corriger les fiches déjà envoyées
                <input
                  value={why}
                  onChange={(e) => setWhy(e.target.value)}
                  required
                  minLength={3}
                  maxLength={500}
                  name="rationale"
                />
              </label>
            )}
            <button type="submit" className="button" disabled={busy} data-testid="payroll-commit">
              {busy
                ? 'Création des fiches…'
                : `Créer ${preview.rows.length > 1 ? `les ${preview.rows.length} fiches` : 'la fiche'} et prévenir`}
            </button>
          </form>
        )}
      </div>
    </Dialog>
  )
}

type BatchLine = { file: File; userId: string; rationale: string }

/** Dépôt groupé (#170) : chaque fichier avec la personne proposée ; la finance corrige ou
 * retire une ligne, puis tout part ensemble (une erreur, et rien ne part). */
function BatchWindow({
  lines,
  view,
  period,
  onChange,
  onClose,
  onDone,
}: {
  lines: BatchLine[]
  view: PayrollView
  period: string
  onChange: (lines: BatchLine[]) => void
  onClose: () => void
  onDone: (count: number) => Promise<void>
}) {
  const [progress, setProgress] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const chosen = lines.map((l) => l.userId).filter(Boolean)
  const twice = new Set(chosen.filter((id, i) => chosen.indexOf(id) !== i))
  const hasSlip = (id: string) =>
    view.employees.some((e) => e.user_id === id && e.payslips.length > 0)
  const ready =
    lines.length > 0 &&
    lines.every((l) => l.userId && (!hasSlip(l.userId) || l.rationale.trim().length >= 3)) &&
    twice.size === 0

  function update(index: number, change: Partial<BatchLine>) {
    onChange(lines.map((l, i) => (i === index ? { ...l, ...change } : l)))
  }

  async function send(event: FormEvent) {
    event.preventDefault()
    setFailure(null)
    try {
      const stored: StoredFile[] = []
      for (const [i, line] of lines.entries()) {
        setProgress(`Envoi des fichiers : ${i + 1} sur ${lines.length}…`)
        stored.push(await uploadPatiently(line.file))
      }
      setProgress('Dépôt des fiches…')
      const count = await depositPayslips(
        period,
        lines.map((l, i) => ({
          user_id: l.userId,
          file_id: stored[i]?.id ?? '',
          ...(hasSlip(l.userId) ? { rationale: l.rationale.trim() } : {}),
        })),
      )
      await onDone(count)
    } catch (error) {
      setFailure(message(error))
    } finally {
      setProgress(null)
    }
  }

  return (
    <Dialog label="Fiches du mois" variant="viewer" onClose={onClose} testId="payroll-batch">
      <form className="import" onSubmit={(e) => void send(e)}>
        <h2>Fiches {of(formatMonth(period).toLowerCase())}</h2>
        <p>Vérifiez à qui va chaque fiche. Rien ne part avant « Envoyer ».</p>
        {failure && (
          <p role="alert" className="notice">
            {failure}
          </p>
        )}
        <ul className="records">
          {lines.map((line, i) => (
            <li
              key={`${line.file.name}-${i}`}
              className="batch-line"
              data-testid="payroll-batch-line"
            >
              <span className="batch-file">{line.file.name}</span>
              <label>
                <span className="sr-only">Personne</span>
                <select
                  value={line.userId}
                  onChange={(e) => update(i, { userId: e.target.value })}
                  aria-invalid={!line.userId || twice.has(line.userId)}
                  data-testid="payroll-batch-person"
                >
                  <option value="">À qui va cette fiche ?</option>
                  {view.employees.map((e) => (
                    <option key={e.user_id} value={e.user_id}>
                      {e.name}
                    </option>
                  ))}
                </select>
              </label>
              {line.userId && twice.has(line.userId) && (
                <small className="problem">Cette personne a déjà une fiche dans la liste.</small>
              )}
              {line.userId && hasSlip(line.userId) && (
                <label>
                  Pourquoi corriger la fiche déjà envoyée
                  <input
                    value={line.rationale}
                    onChange={(e) => update(i, { rationale: e.target.value })}
                    required
                    minLength={3}
                    maxLength={500}
                  />
                </label>
              )}
              <button
                type="button"
                className="button secondary"
                onClick={() => onChange(lines.filter((_, j) => j !== i))}
                data-testid="payroll-batch-remove"
              >
                Retirer
              </button>
            </li>
          ))}
        </ul>
        {progress && <p role="status">{progress}</p>}
        <button
          type="submit"
          className="button"
          disabled={!ready || progress !== null}
          data-testid="payroll-batch-send"
        >
          {lines.length > 1 ? `Envoyer les ${lines.length} fiches` : 'Envoyer la fiche'}
        </button>
      </form>
    </Dialog>
  )
}
