import { useEffect, useState } from 'react'

import { ApiError, fetchPayrollMass, NotSignedInError, type PayrollMass } from '../api'
import Help from '../components/Help'
import PageHeader from '../components/PageHeader'
import { formatMonth, formatXaf } from '../format'

// Masse salariale (SPEC §3.3, porteur 20/12/2026) : fondateurs, associés, Président et finance.
// Totaux seulement, jamais une personne : un pôle de moins de deux personnes rejoint « Autres
// pôles », et sous deux personnes rien n'est montré.

function thisMonth(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; mass: PayrollMass }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function PayrollMassPage() {
  const [period, setPeriod] = useState(thisMonth)
  const [state, setState] = useState<State>({ type: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    fetchPayrollMass(period, controller.signal)
      .then((mass) => setState({ type: 'ready', mass }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [period])

  const mass = state.type === 'ready' ? state.mass : null
  return (
    <main className="page">
      <PageHeader
        title="Masse salariale"
        help={<Help section="masse-salariale" />}
        lead="Les salaires de base du mois, par pôle. Jamais le salaire d'une personne."
        action={
          <label className="month">
            <span className="sr-only">Mois</span>
            <input
              type="month"
              value={period}
              required
              onChange={(e) => e.target.value && setPeriod(e.target.value)}
              data-testid="mass-month"
            />
          </label>
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && (
        <p role="alert">La masse salariale ne vous est pas ouverte.</p>
      )}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {mass && (
        <section className="panel">
          <div className="panel-head">
            <h2>{formatMonth(period)}</h2>
            {mass.total_xaf !== null && (
              <p data-testid="mass-total">
                {mass.headcount} personnes, <strong>{formatXaf(mass.total_xaf)}</strong>
              </p>
            )}
          </div>
          {mass.total_xaf === null && (
            <p data-testid="mass-hidden">
              {mass.headcount === 0
                ? 'Aucun contrat en vigueur ce mois-ci.'
                : 'Moins de deux personnes sous contrat : la masse salariale n’est pas montrée, elle ferait connaître un salaire.'}
            </p>
          )}
          {mass.groups.length > 0 && (
            <div className="table-wrap">
              <table className="table" data-testid="mass">
                <thead>
                  <tr>
                    <th>Pôle</th>
                    <th className="number">Personnes</th>
                    <th className="number">Masse salariale</th>
                    <th className="number">Budget du pôle</th>
                  </tr>
                </thead>
                <tbody>
                  {mass.groups.map((g) => (
                    <tr key={g.department_id ?? 'others'} data-testid="mass-line">
                      <td>{g.name}</td>
                      <td className="number">{g.headcount}</td>
                      <td className="number">{formatXaf(g.total_xaf)}</td>
                      <td className="number">{g.budget_xaf ? formatXaf(g.budget_xaf) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {mass.groups.some((g) => g.department_id === null) && (
            <p className="notice info">
              « Autres pôles » réunit les pôles de moins de deux personnes et les personnes sans
              pôle, pour qu'aucun salaire ne soit reconnaissable.
            </p>
          )}
        </section>
      )}
    </main>
  )
}
