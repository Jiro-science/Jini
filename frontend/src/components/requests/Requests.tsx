import { REQUEST_STATUS, requestNeedsMe, type RequestItem } from '../../expenseRequests'
import { formatDay, formatXaf } from '../../format'
import FilteredList from '../FilteredList'
import { RecordRow } from '../Records'
import Payees from './Payees'
import RequestSheet from './RequestSheet'

const is =
  (...status: RequestItem['status'][]) =>
  (r: RequestItem) =>
    status.includes(r.status)
const KINDS = [
  { key: 'mine', label: 'Pour moi', keeps: requestNeedsMe },
  { key: 'waiting', label: 'En attente', keeps: is('submitted', 'partially_approved', 'blocked') },
  { key: 'approved', label: 'Accordées', keeps: is('approved') },
  { key: 'paying', label: 'En cours de paiement', keeps: is('paying') },
  { key: 'justify', label: 'À justifier', keeps: is('to_justify') },
  { key: 'closed', label: 'Clôturées', keeps: is('closed') },
  { key: 'expired', label: 'Expirées', keeps: is('expired') },
  { key: 'stopped', label: 'Refusées ou annulées', keeps: is('rejected', 'cancelled') },
]

/** L'onglet « Demandes » : ce qui attend la personne d'abord, puis tout le reste. */
export default function Requests({
  requests,
  canSubmit,
  run,
  failure,
  openId,
  onOpen,
  onOpenExpense,
  onChanged,
}: {
  requests: RequestItem[]
  canSubmit: boolean
  run: (action: () => Promise<unknown>) => Promise<boolean>
  failure: string | null
  openId: string | null
  onOpen: (id: string | null) => void
  onOpenExpense: (id: string) => void
  onChanged: () => void
}) {
  const waiting = requests.filter(requestNeedsMe)
  const opened = requests.find((r) => r.id === openId)
  const row = (r: RequestItem) => (
    <RecordRow
      key={r.id}
      testId="request"
      title={r.surplus_of_id ? `Surplus : ${r.description}` : r.description}
      note={[
        r.author,
        r.payee?.name ?? r.beneficiary,
        // Deux demandes liées portent le même nom : le pôle les distingue.
        r.shared_with.length > 0 && r.department,
      ]
        .filter(Boolean)
        .join(' · ')}
      dateLabel="Pour le"
      date={formatDay(r.wanted_on)}
      status={{ ...REQUEST_STATUS[r.status], testId: 'request-status' }}
      amount={formatXaf(Number(r.granted_xaf) > 0 ? r.granted_xaf : r.amount_xaf)}
      onOpen={() => onOpen(r.id)}
    />
  )
  return (
    <div data-testid="requests">
      {waiting.length > 0 && (
        <section className="panel">
          <h2>À traiter</h2>
          <ul className="records" data-testid="requests-waiting">
            {waiting.map(row)}
          </ul>
        </section>
      )}
      <section className="panel">
        <h2>Toutes les demandes</h2>
        {requests.length === 0 ? (
          <p>Aucune demande. Avant d'acheter, demandez l'accord depuis « Nouvelle dépense ».</p>
        ) : (
          <FilteredList
            rows={requests}
            text={(r) =>
              [r.description, r.rationale, r.author, r.department, r.payee?.name, r.beneficiary]
                .filter(Boolean)
                .join(' ')
            }
            placeholder="Chercher une demande, une personne…"
            all="Toutes"
            kinds={KINDS.filter((k) => requests.some(k.keeps))}
            label="Trier les demandes"
            testId="request-filters"
            listTestId="requests-all"
          >
            {row}
          </FilteredList>
        )}
      </section>
      {canSubmit && <Payees onChanged={onChanged} />}
      {opened && (
        <RequestSheet
          key={opened.id}
          request={opened}
          run={run}
          failure={failure}
          onClose={() => onOpen(null)}
          onOpenExpense={onOpenExpense}
          onOpenRequest={onOpen}
        />
      )}
    </div>
  )
}
