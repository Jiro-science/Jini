import { useState, type FormEvent } from 'react'

import {
  ApiError,
  commitWorkbook,
  previewWorkbook,
  type WorkbookPlanLine,
  type WorkbookPreviewData,
  type WorkbookSettings,
  type WorkbookTable,
} from '../api'

// Import du classeur réel « COMPTA » (ADR-0035) : les chiffres absents du classeur (valeur
// d'une action, prix par phase, nature des charges fixes, date) et le sort de chaque excédent
// sont saisis ici ; l'aperçu montre le résultat avant toute écriture. Le serveur relit le
// fichier et refait tous les calculs ; une division qui ne tombe pas juste bloque la ligne.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 })

const KIND: Record<string, string> = {
  capital_contributions: 'Apports au capital',
  fixed_charges: 'Charges fixes',
  investment_promises: 'Investissement application (promesses)',
  company_loans: "Dette de l'entreprise (prêts)",
  other: 'Autre tableau',
}

const EXCESS: Record<string, string> = {
  additional_subscription: 'Souscription complémentaire (actions en plus)',
  current_account: "Compte courant d'associé (l'entreprise doit la somme)",
  loan: "Prêt à l'entreprise",
  donation: 'Don',
  error_refund: 'Erreur de versement, à rembourser',
  other: 'Autre (préciser dans le pourquoi)',
}

const NATURE: Record<string, string> = {
  donation: 'Don (ni dette ni actions)',
  current_account: "Compte courant d'associé",
  loan: "Prêt à l'entreprise",
  capital_contribution: "Apport au capital (actions à la valeur d'une action)",
  other: 'Autre (préciser dans le pourquoi)',
}

function amount(value: string | null | undefined): string {
  if (value === null || value === undefined) return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? XAF.format(parsed) : value
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'import_already_done') return 'Ce classeur a déjà été importé.'
    if (error.code === 'import_line_problem' || error.code === 'import_file_problem')
      return `Import refusé : ${error.message}`
    if (error.status === 422)
      return 'Vérifiez les paramètres : un pourquoi manque ou un prix est vide.'
    if (error.status === 403) return "L'import ne vous est pas ouvert."
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type Draft = {
  shareValue: string
  prices: Record<string, string>
  nature: string
  natureWhy: string
  occurredOn: string
  excess: Record<string, { choice: string; why: string }>
}

function settingsOf(draft: Draft): WorkbookSettings {
  const prices: Record<string, string> = {}
  for (const [phase, price] of Object.entries(draft.prices))
    if (price.trim()) prices[phase] = price.trim().replace(/\s/g, '')
  return {
    share_value: draft.shareValue.trim() ? draft.shareValue.replace(/\s/g, '') : undefined,
    phase_prices: prices,
    charges_nature: draft.nature || undefined,
    charges_rationale: draft.nature ? draft.natureWhy : undefined,
    occurred_on: draft.occurredOn || undefined,
    excess: Object.entries(draft.excess)
      .filter(([, e]) => e.choice)
      .map(([key, e]) => {
        const [sheet, line] = key.split('#')
        return { sheet: sheet ?? '', line: Number(line), choice: e.choice, rationale: e.why }
      }),
  }
}

export default function WorkbookPreview({
  fileId,
  initial,
  onDone,
  onError,
}: {
  fileId: string
  initial: WorkbookPreviewData
  onDone: (result: string) => void
  onError: (message: string) => void
}) {
  const [data, setData] = useState(initial)
  const [draft, setDraft] = useState<Draft>({
    shareValue: '',
    prices: {},
    nature: '',
    natureWhy: '',
    occurredOn: '',
    excess: {},
  })
  const [why, setWhy] = useState('')
  const shown = data.tables.filter((t) => t.kind !== 'other')
  if (shown.length === 0) return null
  const hasCharges = shown.some((t) => t.kind === 'fixed_charges')
  const excessLines = data.plan.filter((p) => Number(p.excess) > 0)
  const blocked = data.plan.filter((p) => !p.ready)
  const fileProblems = [...data.problems, ...shown.flatMap((t) => t.problems)]
  const ready = blocked.length === 0 && fileProblems.length === 0 && !data.already_imported

  async function recompute(event?: FormEvent) {
    event?.preventDefault()
    try {
      setData(await previewWorkbook(fileId, settingsOf(draft)))
    } catch (error) {
      onError(message(error))
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    try {
      const done = await commitWorkbook(fileId, settingsOf(draft), why)
      onDone(
        `${done.movements} mouvement(s) proposé(s) au registre (circuit de validation) ; ${done.kept} ligne(s) gardée(s) avec l'import.`,
      )
    } catch (error) {
      onError(message(error))
    }
  }

  return (
    <div data-testid="workbook-preview">
      <h3>Lecture du classeur</h3>
      {data.already_imported && (
        <p role="alert" data-testid="workbook-already">
          Ce classeur a déjà été importé : un second import est refusé.
        </p>
      )}
      <form className="form" onSubmit={(e) => void recompute(e)} data-testid="workbook-settings">
        <h4>Paramètres (absents du classeur)</h4>
        <label>
          Valeur d'une action (XAF)
          <input
            inputMode="decimal"
            value={draft.shareValue}
            onChange={(e) => setDraft({ ...draft, shareValue: e.target.value })}
            name="share_value"
          />
        </label>
        {data.phases.map((phase) => (
          <label key={phase}>
            Prix de l'action, {phase} (XAF)
            <input
              inputMode="decimal"
              value={draft.prices[phase] ?? ''}
              onChange={(e) =>
                setDraft({ ...draft, prices: { ...draft.prices, [phase]: e.target.value } })
              }
              name={`price-${phase}`}
              data-testid="workbook-phase-price"
            />
          </label>
        ))}
        <label>
          Date des apports
          <input
            type="date"
            value={draft.occurredOn}
            onChange={(e) => setDraft({ ...draft, occurredOn: e.target.value })}
            name="occurred_on"
          />
        </label>
        {hasCharges && (
          <>
            <label>
              Nature des versements pour les charges fixes
              <select
                value={draft.nature}
                onChange={(e) => setDraft({ ...draft, nature: e.target.value })}
                name="charges_nature"
              >
                <option value="">—</option>
                {Object.entries(NATURE).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            {draft.nature && (
              <label>
                Pourquoi
                <input
                  required
                  minLength={3}
                  maxLength={500}
                  value={draft.natureWhy}
                  onChange={(e) => setDraft({ ...draft, natureWhy: e.target.value })}
                  name="charges_rationale"
                />
              </label>
            )}
          </>
        )}
        {excessLines.map((p) => {
          const key = `${p.sheet}#${p.line}`
          const current = draft.excess[key] ?? { choice: '', why: '' }
          const set = (next: { choice: string; why: string }) =>
            setDraft({ ...draft, excess: { ...draft.excess, [key]: next } })
          return (
            <fieldset key={key} data-testid="workbook-excess" style={{ minWidth: 0 }}>
              <legend>
                {p.sheet}, ligne {p.line} : excédent de {amount(p.excess)} XAF
              </legend>
              <select
                value={current.choice}
                onChange={(e) => set({ ...current, choice: e.target.value })}
                name={`excess-${key}`}
              >
                <option value="">—</option>
                {Object.entries(EXCESS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
              {current.choice && (
                <label>
                  Pourquoi
                  <input
                    required
                    minLength={3}
                    maxLength={500}
                    value={current.why}
                    onChange={(e) => set({ ...current, why: e.target.value })}
                    name={`excess-why-${key}`}
                  />
                </label>
              )}
            </fieldset>
          )
        })}
        <button type="submit" className="button secondary" data-testid="workbook-recompute">
          Recalculer
        </button>
      </form>
      {fileProblems.length > 0 && (
        <ul role="alert" data-testid="workbook-file-problems">
          {fileProblems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
      {shown.map((table) => (
        <Table key={`${table.sheet}-${table.header_row}`} table={table} plan={data.plan} />
      ))}
      <form className="form" onSubmit={(e) => void submit(e)}>
        <label>
          Pourquoi cet import
          <input
            required
            minLength={3}
            maxLength={500}
            value={why}
            onChange={(e) => setWhy(e.target.value)}
            name="import_rationale"
          />
        </label>
        <button type="submit" className="button" disabled={!ready} data-testid="workbook-commit">
          {ready ? 'Importer' : `Import impossible : ${blocked.length} ligne(s) à régler`}
        </button>
      </form>
    </div>
  )
}

function result(plan: WorkbookPlanLine | undefined): string {
  if (!plan) return ''
  const parts: string[] = []
  for (const s of plan.subscribe)
    parts.push(`${s.shares} actions à ${amount(s.unit_price)} (libéré ${amount(s.paid)})`)
  for (const [phase, shares] of Object.entries(plan.promised))
    parts.push(`${phase} : ${shares} actions promises`)
  if (plan.excess_choice)
    parts.push(`excédent : ${EXCESS[plan.excess_choice] ?? plan.excess_choice}`)
  return parts.join(' ; ')
}

function Table({ table, plan }: { table: WorkbookTable; plan: WorkbookPlanLine[] }) {
  const amountColumns = table.columns
    .slice(1)
    .filter((c) => c && table.lines.some((l) => c in l.amounts))
  const textColumns = table.columns
    .slice(1)
    .filter((c) => c && table.lines.some((l) => c in l.texts))
  return (
    <section data-testid="workbook-table" data-kind={table.kind}>
      <h4>
        {table.sheet} · ligne {table.header_row} · {KIND[table.kind] ?? table.kind}
      </h4>
      {table.lines.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Ligne</th>
                <th>Nom</th>
                {amountColumns.map((c) => (
                  <th key={c}>{c}</th>
                ))}
                {textColumns.map((c) => (
                  <th key={c}>{c}</th>
                ))}
                <th>Résultat</th>
              </tr>
            </thead>
            <tbody>
              {table.lines.map((line) => {
                const planned = plan.find((p) => p.sheet === table.sheet && p.line === line.line)
                const ok = planned ? planned.ready : line.problems.length === 0
                return (
                  <tr key={line.line} data-testid="workbook-line" data-ok={ok}>
                    <td>{line.line}</td>
                    <td>
                      {line.label}
                      {!line.known && (
                        <small data-testid="workbook-unknown"> (pas encore dans Jini)</small>
                      )}
                    </td>
                    {amountColumns.map((c) => (
                      <td key={c}>{amount(line.amounts[c])}</td>
                    ))}
                    {textColumns.map((c) => (
                      <td key={c}>{line.texts[c] ?? ''}</td>
                    ))}
                    <td>
                      {planned && !planned.ready
                        ? planned.blocking.join(' ; ')
                        : result(planned) || 'OK'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
