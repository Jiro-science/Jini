import type { WorkbookTable } from '../api'

// Aperçu du classeur réel « COMPTA » : chaque tableau avec sa nature, ses montants lus et ses
// contrôles. Rien n'est importé : chaque nature attend une réponse du porteur ou un module.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 })

const KIND: Record<string, string> = {
  capital_contributions: 'Apports au capital',
  fixed_charges: 'Charges fixes',
  investment_promises: 'Investissement application (promesses)',
  company_loans: "Dette de l'entreprise (prêts)",
  other: 'Autre tableau',
}

const STATUS: Record<string, string> = {
  awaiting_share_value:
    "Pas encore importable : la valeur d'une action n'est pas connue, donc aucun nombre d'actions ne peut être inscrit.",
  awaiting_nature:
    'Pas encore importable : la nature de ces versements (don ou autre) reste à confirmer.',
  promises_awaiting_prices:
    "Promesses d'actions, pas des actions émises : le nombre promis se calculera avec le prix fixé pour chaque phase. Rien n'entre au registre avant une augmentation de capital.",
  loans_module_pending: 'Prêts à l’entreprise : le module des prêts arrive plus tard.',
  ignored: 'Ignoré.',
}

function amount(value: string | null | undefined): string {
  if (value === null || value === undefined) return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? XAF.format(parsed) : value
}

export default function WorkbookPreview({ tables }: { tables: WorkbookTable[] }) {
  const shown = tables.filter((t) => t.kind !== 'other')
  if (shown.length === 0) return null
  return (
    <div data-testid="workbook-preview">
      <h3>Lecture du classeur</h3>
      {shown.map((table) => {
        const amountColumns = table.columns
          .slice(1)
          .filter((c) => c && table.lines.some((l) => c in l.amounts))
        const textColumns = table.columns
          .slice(1)
          .filter((c) => c && table.lines.some((l) => c in l.texts))
        return (
          <section
            key={`${table.sheet}-${table.header_row}`}
            data-testid="workbook-table"
            data-kind={table.kind}
            data-status={table.status}
          >
            <h4>
              {table.sheet} · ligne {table.header_row} · {KIND[table.kind] ?? table.kind}
            </h4>
            <p>
              <small>{STATUS[table.status] ?? table.status}</small>
            </p>
            {table.problems.length > 0 && (
              <ul data-testid="workbook-table-problems">
                {table.problems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            )}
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
                      <th>Contrôles</th>
                    </tr>
                  </thead>
                  <tbody>
                    {table.lines.map((line) => (
                      <tr
                        key={line.line}
                        data-testid="workbook-line"
                        data-ok={line.problems.length === 0}
                      >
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
                        <td>{line.problems.length ? line.problems.join(' ; ') : 'OK'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )
      })}
    </div>
  )
}
