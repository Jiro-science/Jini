import { useEffect, useState } from 'react'

import { ApiError, fetchSheet, NotSignedInError, type ShareholderSheet } from '../api'
import Help from '../components/Help'
import Meter from '../components/Meter'
import { formatDay, formatXaf } from '../format'
import PageHeader from '../components/PageHeader'

// Fiche par actionnaire (SPEC §6.B, D41) : capital souscrit, libéré, reste à libérer avec
// échéance, part actuelle, mouvements, programmes financés et prêts. Sa propre fiche par
// défaut ; celle d'un autre (`?id=`) seulement pour qui voit tout le capital.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const PERCENT = new Intl.NumberFormat('fr-FR', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

const TYPE: Record<string, string> = {
  subscription: 'Souscription',
  capital_payment: 'Libération',
  share_transfer: 'Cession',
  cash_contribution: 'Apport en numéraire',
  in_kind_contribution: 'Apport en nature',
  correction: 'Correction',
}

const STATUS: Record<string, string> = {
  proposed: 'Proposé',
  validated: "En délai d'opposition",
  effective: 'Effectif',
  rejected: 'Refusé',
  suspended: 'Suspendu',
  cancelled: 'Annulé',
  blocked: 'Bloqué',
}

function xaf(value: string): string {
  return formatXaf(value)
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; sheet: ShareholderSheet }
  | { type: 'signed-out' }
  | { type: 'missing' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Sheet() {
  const [state, setState] = useState<State>({ type: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    const id = new URLSearchParams(window.location.search).get('id')
    fetchSheet(id, controller.signal)
      .then((sheet) => setState({ type: 'ready', sheet }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 404) setState({ type: 'missing' })
        else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [])

  return (
    <main className="page">
      <p>
        <a href="/capital">← Capital</a>
      </p>
      <PageHeader title="Fiche d'actionnaire" help={<Help section="capital" />} />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'missing' && (
        <p role="alert" data-testid="sheet-missing">
          Aucune fiche d'actionnaire à afficher.
        </p>
      )}
      {state.type === 'forbidden' && <p role="alert">Le capital ne vous est pas ouvert.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && <Content sheet={state.sheet} />}
    </main>
  )
}

function Content({ sheet: s }: { sheet: ShareholderSheet }) {
  return (
    <div data-testid="sheet">
      <h2>
        {s.mine ? 'Ma fiche' : s.name} · {s.kind === 'founder' ? 'fondateur' : 'associé'}
      </h2>
      <dl className="details">
        <dt>Actions effectives</dt>
        <dd data-testid="sheet-shares">
          {XAF.format(s.shares)} sur {XAF.format(s.total_shares)} (
          {PERCENT.format(Number(s.percent))} %)
        </dd>
        <dt>Capital souscrit</dt>
        <dd>{xaf(s.subscribed_xaf)}</dd>
        <dt>Capital libéré</dt>
        <dd>
          {xaf(s.paid_xaf)}
          {Number(s.subscribed_xaf) > 0 && (
            <Meter
              value={(Number(s.paid_xaf) / Number(s.subscribed_xaf)) * 100}
              label="Part du capital souscrit libérée"
              testId="sheet-paid"
            />
          )}
        </dd>
        <dt>Reste à libérer</dt>
        <dd data-testid="sheet-remaining">
          {xaf(s.remaining_xaf)}
          {s.next_due && ` · prochaine échéance le ${formatDay(s.next_due)}`}
        </dd>
      </dl>
      <h3>Souscriptions</h3>
      {s.subscriptions.length === 0 && <p>Aucune souscription.</p>}
      {s.subscriptions.length > 0 && (
        <div className="table-wrap">
          <table className="table" data-testid="sheet-subscriptions">
            <thead>
              <tr>
                <th>Date</th>
                <th className="number">Actions</th>
                <th className="number">Prix</th>
                <th className="number">Souscrit</th>
                <th className="number">Libéré</th>
                <th className="number">Reste</th>
                <th>Échéance</th>
                <th>Statut</th>
              </tr>
            </thead>
            <tbody>
              {s.subscriptions.map((line) => (
                <tr key={line.id}>
                  <td>{formatDay(line.occurred_on)}</td>
                  <td className="number">{XAF.format(line.shares)}</td>
                  <td className="number">{line.unit_price ? xaf(line.unit_price) : '—'}</td>
                  <td className="number">{xaf(line.subscribed_xaf)}</td>
                  <td className="number">{xaf(line.paid_xaf)}</td>
                  <td className="number">{xaf(line.remaining_xaf)}</td>
                  <td>{line.due_date ? formatDay(line.due_date) : '—'}</td>
                  <td>
                    {STATUS[line.status] ?? line.status}
                    {line.funding_round && ` · ${line.funding_round}`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h3>Programmes financés</h3>
      {s.programs.length === 0 && <p>Aucune libération rattachée à un programme.</p>}
      <ul>
        {s.programs.map((p) => (
          <li key={p.program}>
            {p.program} : {xaf(p.paid_xaf)}
          </li>
        ))}
      </ul>
      <h3>Prêts à l'entreprise</h3>
      {s.loans.length === 0 && <p>Aucun prêt.</p>}
      <ul>
        {s.loans.map((loan) => (
          <li key={loan.id}>
            {formatDay(loan.granted_on)} · {xaf(loan.amount_xaf)} · restant dû{' '}
            {xaf(loan.outstanding_xaf)}
          </li>
        ))}
      </ul>
      <h3>Tous les mouvements</h3>
      <ul className="list movements" data-testid="sheet-movements">
        {s.movements.map((m) => (
          <li key={m.id}>
            <small>
              {formatDay(m.occurred_on)} · {TYPE[m.type] ?? m.type}
              {m.outgoing && ' (cédées)'} · {XAF.format(m.shares)} actions · {xaf(m.amount_xaf)} ·{' '}
              {STATUS[m.status] ?? m.status}
            </small>
          </li>
        ))}
      </ul>
    </div>
  )
}
