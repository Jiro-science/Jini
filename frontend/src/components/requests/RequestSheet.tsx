import { useState, type FormEvent, type ReactNode } from 'react'

import { uploadFile } from '../../api'
import {
  actOnRequest,
  FUNDING,
  MEANS,
  PERIODICITY,
  plainAmount,
  REQUEST_STATUS,
  type Means,
  type RequestAction,
  type RequestItem,
} from '../../expenseRequests'
import { amountOf, formatDay, formatOriginal, formatXaf, isoToday } from '../../format'
import { AmountField, Choice, FormFoot, Optional, RecentDay, Why } from '../Fields'
import FileDrop from '../FileDrop'
import ReasonForm from '../ReasonForm'
import Receipts from '../Receipts'
import { RecordSheet } from '../Records'
import { PayeePayoutPeek } from './Payees'

type Run = (action: () => Promise<unknown>) => Promise<boolean>
type Mode =
  | 'idle'
  | 'reject'
  | 'withdraw'
  | 'extend'
  | 'surplus'
  | 'expenses'
  | 'pay'
  | 'justify'
  | 'return'
  | 'close'

/** Une demande du début à la fin : ses montants, sa frise, et le geste attendu en bas. */
export default function RequestSheet({
  request: r,
  run,
  failure,
  onClose,
  onOpenExpense,
  onOpenRequest,
}: {
  request: RequestItem
  run: Run
  failure: string | null
  onClose: () => void
  onOpenExpense: (id: string) => void
  onOpenRequest: (id: string) => void
}) {
  const [mode, setMode] = useState<Mode>('idle')
  const status = REQUEST_STATUS[r.status]
  const granted = Number(r.granted_xaf) > 0
  const act = (action: RequestAction, body: Record<string, unknown> = {}) =>
    run(() => actOnRequest(r.id, action, body))
  const back = () => setMode('idle')
  const reason = (action: RequestAction, label: string, submit: string) => (
    <ReasonForm
      label={label}
      name="reason"
      submit={submit}
      testId={`request-${action}-confirm`}
      onBack={back}
      onSubmit={(why) => act(action, { reason: why })}
    />
  )
  const forms: Record<Exclude<Mode, 'idle'>, () => ReactNode> = {
    reject: () => reason('reject', 'Pourquoi refuser', 'Confirmer le refus'),
    withdraw: () => reason('withdraw', 'Pourquoi annuler', "Confirmer l'annulation"),
    extend: () => reason('extend', 'Pourquoi prolonger', 'Prolonger la demande'),
    close: () => reason('close', 'Pourquoi clôturer ainsi', 'Clôturer la demande'),
    surplus: () => <SurplusForm request={r} onBack={back} onSubmit={(b) => act('surplus', b)} />,
    expenses: () => <PartForm request={r} onBack={back} onSubmit={(b) => act('expenses', b)} />,
    pay: () => <PartForm request={r} pay onBack={back} onSubmit={(b) => act('pay', b)} />,
    justify: () => <JustifyForm request={r} onBack={back} onSubmit={(b) => act('justify', b)} />,
    return: () => <ReturnForm request={r} onBack={back} onSubmit={(b) => act('return', b)} />,
  }
  const buttons: { mode: Mode | 'approve'; label: string; shown: boolean; main?: boolean }[] = [
    { mode: 'withdraw', label: 'Annuler ma demande', shown: r.can_withdraw },
    { mode: 'reject', label: 'Refuser', shown: r.can_decide },
    { mode: 'approve', label: 'Valider', shown: r.can_decide, main: true },
    { mode: 'extend', label: 'Prolonger', shown: r.can_extend },
    { mode: 'surplus', label: 'Demander un surplus', shown: r.can_ask_more },
    { mode: 'close', label: 'Clôturer', shown: r.can_close, main: r.status === 'to_justify' },
    { mode: 'return', label: 'Reste rendu', shown: r.can_return, main: true },
    { mode: 'justify', label: 'Justifier mon avance', shown: r.can_justify, main: true },
    {
      mode: 'expenses',
      label: r.funding === 'refund' ? "J'ai fait l'achat" : 'Ajouter une facture',
      shown: r.can_add,
      main: !r.can_pay,
    },
    {
      mode: 'pay',
      label:
        r.funding !== 'advance'
          ? 'Payer'
          : Number(r.missing_xaf) > 0
            ? 'Compléter'
            : "Verser l'avance",
      shown: r.can_pay,
      main: true,
    },
  ]
  const press = (next: Mode | 'approve') => {
    if (next === 'approve') void act('approve')
    // Rien d'anormal : la clôture se fait d'un geste.
    else if (next === 'close' && Number(r.missing_xaf) === 0 && r.status !== 'approved')
      void act('close')
    else setMode(next)
  }
  const shown = buttons.filter((b) => b.shown)

  return (
    <RecordSheet
      testId="request-sheet"
      title={r.description}
      amount={formatXaf(granted ? r.granted_xaf : r.amount_xaf)}
      status={status}
      facts={[
        ['Pourquoi', r.rationale],
        ['Pour quand', formatDay(r.wanted_on)],
        ['En euros', r.currency === 'XAF' ? null : formatOriginal(r.amount_original, r.currency)],
        ['Demandée par', r.mine ? 'Vous' : r.author],
        ['Pour', r.payee?.name ?? r.beneficiary],
        ['Qui paie', FUNDING[r.funding].label],
        ['Catégorie', r.category],
        ['Pôle', r.department],
        ['Revient', r.periodicity && PERIODICITY[r.periodicity]],
        ['Budget', r.over_budget && 'Au-delà du budget du mois : le Président valide aussi'],
        ['Lien déclaré', r.conflict && `${r.conflict} (${r.conflict_reason})`],
        ['Objectif', r.objective],
        ['Programme', [r.program, r.phase].filter(Boolean).join(', ')],
        ['Expire le', r.until && formatDay(r.until)],
      ]}
      failure={failure}
      onClose={onClose}
      actions={
        mode !== 'idle' ? (
          forms[mode]()
        ) : shown.length > 0 ? (
          <div className="actions">
            {shown.map((b) => (
              <button
                key={b.mode}
                type="button"
                className={b.main ? 'button' : 'button secondary'}
                onClick={() => press(b.mode)}
                data-testid={`request-${b.mode}`}
              >
                {b.label}
              </button>
            ))}
          </div>
        ) : undefined
      }
    >
      <Track request={r} />
      {granted && (
        <dl className="facts" data-testid="request-amounts">
          <Amount label="Accordé" value={r.granted_xaf} />
          <Amount label="Payé" value={r.paid_xaf} />
          <Amount label="Reste" value={r.left_xaf} />
        </dl>
      )}
      {Number(r.to_return_xaf) > 0 && (
        <p className="notice" data-testid="request-to-return">
          Reste d'avance à rendre à la finance : {formatXaf(r.to_return_xaf)}.
        </p>
      )}
      {Number(r.missing_xaf) > 0 && (
        <p className="notice" data-testid="request-missing">
          Il manque {formatXaf(r.missing_xaf)} : la finance complète.
        </p>
      )}
      {r.payee && r.can_pay && <PayeePayoutPeek id={r.payee.id} />}
      {r.installments.length > 0 && (
        <section>
          <h3>Versements prévus</h3>
          <ul className="history">
            {r.installments.map((i) => (
              <li key={i.due_on + i.amount_xaf}>
                <strong>{formatXaf(i.amount_xaf)}</strong>
                <small>le {formatDay(i.due_on)}</small>
              </li>
            ))}
          </ul>
        </section>
      )}
      <Timeline request={r} onOpenExpense={onOpenExpense} />
      {r.surpluses.length > 0 && (
        <section>
          <h3>Surplus demandés</h3>
          <ul className="history">
            {r.surpluses.map((s) => (
              <li key={s.id} data-testid="request-surplus-line">
                <button type="button" className="link-button" onClick={() => onOpenRequest(s.id)}>
                  +{formatXaf(s.amount_xaf)} · {REQUEST_STATUS[s.status].label}
                </button>
                <small>{s.rationale}</small>
              </li>
            ))}
          </ul>
        </section>
      )}
      {r.surplus_of_id && (
        <button
          type="button"
          className="link-button"
          onClick={() => onOpenRequest(r.surplus_of_id ?? '')}
        >
          Voir la demande d'origine
        </button>
      )}
      {r.shared_with.map((id) => (
        <button key={id} type="button" className="link-button" onClick={() => onOpenRequest(id)}>
          Voir la part de l'autre pôle
        </button>
      ))}
      {r.commitment_id && (
        <p>
          <a href="/engagements" data-testid="request-commitment">
            Voir l'engagement créé
          </a>
        </p>
      )}
      {r.can_make_asset && (
        <div className="notice info">
          <p>Ce bien n'est pas encore au patrimoine.</p>
          <a className="button" href={`/patrimoine#achat-${r.id}`} data-testid="request-asset">
            L'ajouter au patrimoine
          </a>
        </div>
      )}
      <Receipts
        module="expense-requests"
        id={r.id}
        count={r.quotes + r.receipts + r.payments.reduce((sum, p) => sum + p.files, 0)}
      />
    </RecordSheet>
  )
}

function Amount({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{formatXaf(value)}</dd>
    </div>
  )
}

/** Où l'on en est, d'un coup d'œil. */
function Track({ request: r }: { request: RequestItem }) {
  if (r.surplus_of_id || ['rejected', 'cancelled', 'expired'].includes(r.status)) return null
  const paid = Number(r.paid_xaf) > 0
  const steps = r.periodicity
    ? ['Demandée', 'Accordée', 'Engagement']
    : ['Demandée', 'Accordée', 'Payée', 'Justifiée', 'Clôturée']
  const done =
    r.status === 'closed'
      ? steps.length
      : r.status === 'to_justify'
        ? r.steps.some((s) => s.kind === 'justified')
          ? 4
          : 3
        : paid
          ? 3
          : r.status === 'approved' || r.status === 'paying'
            ? 2
            : 1
  return (
    <ol className="progress" aria-label="Avancement" data-testid="request-track" data-done={done}>
      {steps.map((step, i) => (
        <li
          key={step}
          data-done={i < done || undefined}
          aria-current={i === done - 1 ? 'step' : undefined}
        >
          {step}
        </li>
      ))}
    </ol>
  )
}

const STEP: Record<string, string> = {
  approved: 'Validée',
  rejected: 'Refusée',
  cancelled: 'Annulée',
  extended: 'Prolongée',
  expired: 'Expirée',
  justified: 'Avance justifiée',
  closed: 'Clôturée',
}

/** La frise : chaque étape et chaque versement, dans l'ordre. */
function Timeline({
  request: r,
  onOpenExpense,
}: {
  request: RequestItem
  onOpenExpense: (id: string) => void
}) {
  type Line = { at: string; title: ReactNode; notes: (string | null | false)[] }
  const lines: Line[] = [
    {
      at: r.submitted_at,
      title: 'Demandée',
      notes: [`${r.mine ? 'Vous' : r.author}, ${formatXaf(r.amount_xaf)}`],
    },
    ...r.steps.map((s) => ({
      at: s.at,
      title: STEP[s.kind] ?? s.kind,
      notes: [
        s.by,
        s.spent_xaf && `${formatXaf(s.spent_xaf)} dépensés`,
        s.until && `jusqu'au ${formatDay(s.until)}`,
        s.reason,
      ],
    })),
    ...r.payments.map((p) => ({
      at: p.at,
      title: (
        <button
          type="button"
          className="link-button"
          onClick={() => onOpenExpense(p.expense_id)}
          data-testid="request-payment"
          data-status={p.status}
        >
          {formatXaf(p.amount_xaf)} ·{' '}
          {p.status === 'paid' ? 'Payé' : p.status === 'to_pay' ? 'À payer' : 'Annulé'}
        </button>
      ),
      notes: [
        p.means && MEANS[p.means],
        p.paid_on && formatDay(p.paid_on) !== formatDay(p.at) && `le ${formatDay(p.paid_on)}`,
        p.files === 0 && r.funding !== 'advance' && p.status !== 'cancelled' && 'sans justificatif',
      ],
    })),
  ].toSorted((one, two) => Date.parse(one.at) - Date.parse(two.at))
  return (
    <section data-testid="request-timeline">
      <h3>Suivi</h3>
      <ul className="history">
        {lines.map((line, i) => (
          <li key={i}>
            <strong>{line.title}</strong>
            <small>
              {[formatDay(line.at.slice(0, 10)), ...line.notes].filter(Boolean).join(' · ')}
            </small>
          </li>
        ))}
      </ul>
    </section>
  )
}

type FormProps = {
  request: RequestItem
  onBack: () => void
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}

/** Un petit formulaire du bas de la fiche : il se ferme seulement si le serveur a accepté. */
function ActionForm({
  submit,
  outcome,
  testId,
  onBack,
  send,
  children,
}: {
  submit: string
  outcome?: string
  testId: string
  onBack: () => void
  send: () => Promise<boolean>
  children: ReactNode
}) {
  const [busy, setBusy] = useState(false)
  const [refused, setRefused] = useState(false)
  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setRefused(false)
    try {
      if (await send()) onBack()
    } catch {
      setRefused(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="form" onSubmit={(event) => void onSubmit(event)}>
      {refused && <p role="alert">Fichier refusé : PDF, photo, Word ou Excel, 20 Mo au plus.</p>}
      {children}
      <FormFoot submit={submit} outcome={outcome} busy={busy} testId={testId}>
        <button type="button" className="button secondary" onClick={onBack}>
          Revenir
        </button>
      </FormFoot>
    </form>
  )
}

const uploaded = (files: File[]) => Promise.all(files.map(async (f) => (await uploadFile(f)).id))

/** Un versement : une facture à payer, un achat à rembourser, ou le paiement par la finance. */
function PartForm({ request: r, pay = false, onBack, onSubmit }: FormProps & { pay?: boolean }) {
  const used = r.payments
    .filter((p) => p.status !== 'cancelled')
    .reduce((sum, p) => sum + Number(p.amount_xaf), 0)
  const missing = Number(r.missing_xaf)
  const left = missing > 0 ? missing : Number(r.left_xaf)
  const [amount, setAmount] = useState(() =>
    r.currency === 'EUR'
      ? used === 0
        ? r.amount_original.replace('.', ',')
        : ''
      : String(left || ''),
  )
  const [day, setDay] = useState(isoToday)
  const [means, setMeans] = useState<Means | ''>(r.funding === 'advance' ? 'mobile_money' : '')
  const [reference, setReference] = useState('')
  const [why, setWhy] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const rate = r.currency === 'EUR' ? 655.957 : 1
  // Au-dessus de l'accordé, dans la marge : dire pourquoi.
  const above = used + Math.round((amountOf(amount) ?? 0) * rate) > Number(r.granted_xaf)
  return (
    <ActionForm
      submit={pay ? 'Confirmer le paiement' : 'Envoyer à la finance'}
      outcome={pay ? undefined : 'Déjà accordé : la finance paiera sans nouvelle validation.'}
      testId="request-part-confirm"
      onBack={onBack}
      send={async () =>
        onSubmit({
          amount: plainAmount(amount),
          spent_on: day,
          rationale: above ? why : null,
          file_ids: await uploaded(files),
          ...(pay && {
            pay: { paid_on: day, reference: reference.trim() || null, means: means || null },
          }),
        })
      }
    >
      <AmountField
        label={pay ? 'Montant versé' : 'Montant de la facture ou du reçu'}
        name="part_amount"
        value={amount}
        onChange={setAmount}
        currency={r.currency}
        hint={`Jusqu'à ${formatXaf(Number(r.ceiling_xaf) - used)} sans nouvel accord.`}
      />
      {above && (
        <Why label="Pourquoi plus que prévu" name="part_why" value={why} onChange={setWhy} />
      )}
      <RecentDay
        label={pay ? 'Payé le' : "Date de l'achat"}
        name="part_day"
        value={day}
        onChange={setDay}
        max={isoToday()}
      />
      {pay && (
        <Choice
          legend="Par"
          name="means"
          value={means}
          onChange={(value) => setMeans(value as Means)}
          options={Object.entries(MEANS).map(([value, label]) => ({ value, label }))}
        />
      )}
      {pay && (
        <Optional label="Ajouter la référence du paiement" testId="request-part-reference">
          <label>
            Référence, jamais un RIB
            <input
              maxLength={100}
              name="part_reference"
              value={reference}
              onChange={(event) => setReference(event.target.value)}
            />
          </label>
        </Optional>
      )}
      {r.funding !== 'advance' && (
        <FileDrop
          label="Joindre la facture ou le reçu"
          files={files}
          multiple
          onFiles={setFiles}
          testId="request-part-files"
        />
      )}
    </ActionForm>
  )
}

function JustifyForm({ request: r, onBack, onSubmit }: FormProps) {
  const [spent, setSpent] = useState('')
  const [day, setDay] = useState(isoToday)
  const [files, setFiles] = useState<File[]>([])
  const gap = Number(r.paid_xaf) - (amountOf(spent) ?? 0)
  return (
    <ActionForm
      submit="Envoyer mes justificatifs"
      outcome={
        spent === ''
          ? `Vous avez reçu ${formatXaf(r.paid_xaf)}.`
          : gap > 0
            ? `Il vous restera ${formatXaf(gap)} à rendre à la finance.`
            : gap < 0
              ? `La finance vous complétera ${formatXaf(-gap)}.`
              : 'Le compte est bon : rien à rendre.'
      }
      testId="request-justify-confirm"
      onBack={onBack}
      send={async () =>
        onSubmit({
          spent_xaf: plainAmount(spent),
          purchased_on: day,
          file_ids: await uploaded(files),
        })
      }
    >
      <AmountField label="Montant dépensé" name="spent" value={spent} onChange={setSpent} />
      <RecentDay
        label="Achat fait le"
        name="purchased_on"
        value={day}
        onChange={setDay}
        max={isoToday()}
      />
      <FileDrop
        label="Joindre les reçus"
        files={files}
        multiple
        onFiles={setFiles}
        testId="request-justify-files"
      />
    </ActionForm>
  )
}

function ReturnForm({ request: r, onBack, onSubmit }: FormProps) {
  const [day, setDay] = useState(isoToday)
  return (
    <ActionForm
      submit={`J'ai reçu ${formatXaf(r.to_return_xaf)}`}
      outcome="La dépense baissera d'autant."
      testId="request-return-confirm"
      onBack={onBack}
      send={() => onSubmit({ returned_on: day })}
    >
      <RecentDay
        label="Reçu le"
        name="returned_on"
        value={day}
        onChange={setDay}
        max={isoToday()}
      />
    </ActionForm>
  )
}

function SurplusForm({ request: r, onBack, onSubmit }: FormProps) {
  const [amount, setAmount] = useState('')
  const [why, setWhy] = useState('')
  return (
    <ActionForm
      submit="Demander le surplus"
      outcome="Il repasse par une validation, sur le montant total."
      testId="request-surplus-confirm"
      onBack={onBack}
      send={() => onSubmit({ amount: plainAmount(amount), rationale: why })}
    >
      <AmountField
        label="En plus de l'accordé"
        name="surplus_amount"
        value={amount}
        onChange={setAmount}
        currency={r.currency}
      />
      <Why name="surplus_why" value={why} onChange={setWhy} />
    </ActionForm>
  )
}
