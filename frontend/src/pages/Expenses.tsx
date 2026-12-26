import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'

import {
  ApiError,
  createExpenseCategory,
  fetchExpensePayout,
  type Payout,
  fetchExpenses,
  fetchExpenseSummary,
  NotSignedInError,
  submitExpense,
  type ExpenseItem,
  type ExpenseSummary,
  type ExpenseView,
} from '../api'
import ExpenseSelection from '../components/ExpenseSelection'
import { useKeptState } from '../navigation'
import ExpenseStatus from '../components/ExpenseStatus'
import ExpenseSheet from '../components/ExpenseSheet'
import RequestForm from '../components/requests/RequestForm'
import Requests from '../components/requests/Requests'
import {
  fetchExpenseRequests,
  requestFailure,
  requestInAddress,
  requestNeedsMe,
  requestsInAddress,
  submitRequest,
  type RequestItem,
} from '../expenseRequests'
import FileDrop from '../components/FileDrop'
import DayLine from '../components/DayLine'
import MonthLine from '../components/MonthLine'
import {
  AmountField,
  Choice,
  DateField,
  FormFoot,
  Optional,
  RecentDay,
  ShortChoice,
} from '../components/Fields'
import { PeriodChoice } from '../components/Period'
import Steps, { Recap } from '../components/Steps'
import { AllMonths, OneMonth } from '../components/Totals'
import Help from '../components/Help'
import Icon, { Subject } from '../components/Icon'
import NewItem from '../components/NewItem'
import KeyFigure from '../components/KeyFigure'
import PageHeader from '../components/PageHeader'
import { expenseFailure } from '../expenseState'
import { idInAddress } from '../messaging/share'
import {
  equivalent,
  formatDay,
  formatMonth,
  formatXaf,
  isoToday,
  latestFirst,
  monthName,
  of,
} from '../format'
import { monthsOf, type Amount } from '../months'
import { focusField } from '../components/usePhone'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import { uploadAll, uploadFailure } from '../uploads'
import Waiting from '../components/Waiting'

// Dépenses (SPEC §6.C, circuit §5.3). Saisie plus rapide qu'un message : pôle et date
// pré-remplis, photo du justificatif prise directement sur le téléphone. Valider ou refuser
// (motif obligatoire) n'apparaît que pour le valideur attendu ; le serveur reste seul juge.

// Lignes affichées d'abord dans l'historique ; la recherche apparaît au-delà de ce nombre.
const SHORT_LIST = 8
const PAGE_SIZE = 25

// Ce qui attend un geste de la personne : décider, payer, ou fournir un justificatif.
function needsMe(e: ExpenseItem): boolean {
  return (
    e.can_decide ||
    e.can_settle ||
    e.corrections.some((c) => c.can_decide) ||
    // Une avance de frais se justifie depuis sa demande, après l'achat.
    (e.mine && e.files === 0 && !e.advance && e.status !== 'rejected' && e.status !== 'cancelled')
  )
}

function matches(e: ExpenseItem, search: string): boolean {
  const text = [e.description, e.rationale, e.category, e.department, e.author, e.amount_xaf]
  return text.join(' ').toLocaleLowerCase('fr').includes(search.trim().toLocaleLowerCase('fr'))
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: ExpenseView }
  | { type: 'signed-out' }
  | { type: 'summary'; summary: ExpenseSummary }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Expenses() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [requests, setRequests] = useState<RequestItem[] | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    // Sans les demandes, les dépenses restent utilisables.
    show(() => fetchExpenseRequests(controller.signal), setRequests).catch(() => undefined)
    show(
      () => fetchExpenses(controller.signal),
      (view) => setState({ type: 'ready', view }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else if (error instanceof ApiError && error.status === 403)
        // Associé extérieur : totaux et grosses dépenses seulement (RG-17).
        show(
          () => fetchExpenseSummary(controller.signal),
          (summary) => setState({ type: 'summary', summary }),
        ).catch(() => setState({ type: 'forbidden' }))
      else setState({ type: 'error' })
    })
    return () => controller.abort()
  }, [])

  async function reload() {
    const [view, asked] = await Promise.all([
      fetchExpenses(),
      fetchExpenseRequests().catch(() => null),
    ])
    setState({ type: 'ready', view })
    if (asked) setRequests(asked)
  }

  async function attempt(
    action: () => Promise<unknown>,
    why: (error: unknown) => string,
  ): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      await reload()
      return true
    } catch (error) {
      setFailure(why(error))
      return false
    }
  }

  return (
    <main className="page">
      {state.type !== 'ready' && <PageHeader title="Dépenses" help={<Help section="depenses" />} />}
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Les dépenses ne vous sont pas ouvertes.</p>}
      {state.type === 'summary' && <Summary summary={state.summary} />}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && (
        <Ready
          view={state.view}
          requests={requests}
          run={(action) => attempt(action, expenseFailure)}
          ask={(action) => attempt(action, requestFailure)}
          reload={reload}
          failure={failure}
        />
      )}
    </main>
  )
}

type Run = (action: () => Promise<unknown>) => Promise<boolean>

// Ordre de lecture : saisir, ce qui attend la personne, puis l'historique.
function Ready({
  view,
  requests,
  run,
  ask,
  reload,
  failure,
}: {
  view: ExpenseView
  /** `null` : pas encore lues, ou indisponibles. */
  requests: RequestItem[] | null
  run: Run
  ask: Run
  reload: () => Promise<void>
  failure: string | null
}) {
  const canSubmit = view.departments.length > 0 && view.categories.length > 0
  const [openId, setOpenId] = useState(idInAddress)
  const [askedId, setAskedId] = useState(requestInAddress)
  const [tab, setTab] = useKeptState<'expenses' | 'requests'>(
    'tab',
    requestsInAddress() ? 'requests' : 'expenses',
  )
  const waitingRequests = requests?.filter(requestNeedsMe).length ?? 0
  const opened = view.expenses.find((e) => e.id === openId)
  const [search, setSearch] = useKeptState('search', '')
  const [shown, setShown] = useKeptState('shown', PAGE_SIZE)
  const [filter, setFilter] = useKeptState<Filter>('filter', fromAddress())
  const [month, setMonth] = useKeptState<string | null>('month', null)
  const [picked, setPicked] = useState<string[]>([])
  const waiting = view.expenses.filter(needsMe)
  // Sans tri : ce qui attend la personne à part, puis l'historique. Avec : une seule liste.
  const past = latestFirst(
    view.expenses
      .filter((e) => (filter === 'all' ? month || !needsMe(e) : FILTERS[filter].keeps(e)))
      .filter((e) => !month || e.spent_on.startsWith(month)),
  )
  const choose = (next: Filter) => {
    setFilter(next)
    setSearch('')
    setShown(PAGE_SIZE)
  }
  const found = past.filter((e) => matches(e, search))
  // Ce qui a été engagé : dépenses approuvées, payées ou non.
  const spent = view.expenses
    .filter((e) => e.status === 'approved' && e.payment_status !== 'cancelled')
    .map((e) => ({ period: e.spent_on, type: e.category, amount: Number(e.amount_xaf) }))
  return (
    <>
      <PageHeader
        title="Dépenses"
        help={<Help section="depenses" />}
        lead={waitingLead(waiting.length + waitingRequests)}
        action={
          canSubmit && (
            <NewItem
              label="Nouvelle dépense"
              done="Votre dépense est bien enregistrée. Elle attend maintenant sa validation."
              testId="expense-new"
              failure={failure}
              initiallyOpen={['#nouvelle', '#demander'].includes(window.location.hash)}
            >
              {(closing) => (
                <PaidOrAsk>
                  {(start, head) =>
                    start === 'ask' ? (
                      <RequestForm
                        view={view}
                        head={head}
                        onSubmit={closing(async (body: Record<string, unknown>) => {
                          const sent = await ask(() => submitRequest(body))
                          if (sent) setTab('requests')
                          return sent
                        }, 'Votre demande est bien envoyée. La réponse arrivera ici, dans « Demandes ».')}
                      />
                    ) : (
                      <SubmitForm
                        view={view}
                        head={head}
                        onSubmit={closing((body: Record<string, unknown>) =>
                          run(() => submitExpense(body)),
                        )}
                      />
                    )
                  }
                </PaidOrAsk>
              )}
            </NewItem>
          )
        }
      />
      {failure && (
        <p role="alert" data-testid="expense-error">
          {failure}
        </p>
      )}
      {requests && (
        <div className="segmented wide expense-tabs" role="radiogroup" aria-label="Que voir ?">
          {(
            [
              ['expenses', 'Dépenses', 0],
              ['requests', 'Demandes', waitingRequests],
            ] as const
          ).map(([key, label, count]) => (
            <label key={key}>
              <input
                type="radio"
                name="expense-tab"
                checked={tab === key}
                onChange={() => setTab(key)}
                data-testid={`tab-${key}`}
              />
              {label}
              {count > 0 && <small data-testid="requests-count">{count}</small>}
            </label>
          ))}
        </div>
      )}
      {requests && tab === 'requests' ? (
        <Requests
          requests={requests}
          canSubmit={canSubmit}
          run={ask}
          failure={failure}
          openId={askedId}
          onOpen={setAskedId}
          onOpenExpense={(id) => {
            setAskedId(null)
            setOpenId(id)
          }}
          onChanged={() => void reload().catch(() => undefined)}
        />
      ) : (
        <>
          <Figures expenses={view.expenses} filter={filter} onFilter={choose} />
          <Chips expenses={view.expenses} filter={filter} onFilter={choose} />
          {view.departments.length > 0 && view.categories.length === 0 && (
            <p>Aucune catégorie de dépense : la finance doit en créer une d'abord.</p>
          )}
          {view.expenses.length === 0 && <p>Aucune dépense pour l'instant.</p>}
          {filter === 'all' && waiting.length > 0 && (
            <section className="panel">
              <h2>À traiter</h2>
              <ExpenseSelection expenses={waiting} picked={picked} onPick={setPicked} run={run} />
              <ExpenseRows
                expenses={waiting}
                onOpen={setOpenId}
                testId="expenses-waiting"
                waiting
                pick={{ picked, onPick: setPicked }}
              />
            </section>
          )}
          {view.expenses.length > 0 && (
            <PeriodChoice
              month={month}
              onChange={(next) => {
                setMonth(next)
                setShown(PAGE_SIZE)
              }}
              start={isoToday().slice(0, 7)}
              max={isoToday().slice(0, 7)}
              testId="expense-period"
            />
          )}
          {filter === 'all' && <Trend rows={spent} month={month} />}
          {past.length === 0 && (filter !== 'all' || month) && (
            <p data-testid="expense-none">
              {month ? `Aucune dépense en ${monthName(month)}.` : 'Plus rien dans cette liste.'}
            </p>
          )}
          {past.length > 0 && (
            <section className="panel">
              <div className="section-head">
                <h2>
                  {filter === 'all' ? 'Historique' : FILTERS[filter].label}
                  {month ? ` ${of(formatMonth(month).toLowerCase())}` : ', tous les mois'}
                </h2>
                {past.length > SHORT_LIST && (
                  <input
                    type="search"
                    placeholder="Motif, personne, catégorie…"
                    aria-label="Rechercher une dépense"
                    value={search}
                    onChange={(event) => {
                      setSearch(event.target.value)
                      setShown(PAGE_SIZE)
                    }}
                    data-testid="expense-search"
                  />
                )}
              </div>
              {found.length === 0 && <p>Aucune dépense ne correspond à « {search} ».</p>}
              {filter === 'decide' && (
                <ExpenseSelection expenses={found} picked={picked} onPick={setPicked} run={run} />
              )}
              <ExpenseRows
                expenses={found.slice(0, shown)}
                onOpen={setOpenId}
                testId="expenses"
                pick={filter === 'decide' ? { picked, onPick: setPicked } : undefined}
              />
              {found.length > shown && (
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setShown(shown + PAGE_SIZE)}
                >
                  Afficher la suite ({found.length - shown})
                </button>
              )}
            </section>
          )}
        </>
      )}
      {opened && (
        <ExpenseSheet
          key={opened.id}
          expense={opened}
          run={run}
          failure={failure}
          onClose={() => setOpenId(null)}
          onRequest={
            requests?.some((r) => r.id === opened.request_id)
              ? () => {
                  setOpenId(null)
                  setTab('requests')
                  setAskedId(opened.request_id ?? null)
                }
              : undefined
          }
          payout={
            opened.can_settle && opened.paid_by === 'employee' && <Reimbursement id={opened.id} />
          }
        />
      )}
      {view.can_manage_categories && (
        <details className="disclosure">
          <summary>Gérer les catégories</summary>
          <p>
            {view.categories.length > 0
              ? `Catégories actuelles : ${view.categories.map((c) => c.name).join(', ')}.`
              : 'Aucune catégorie pour le moment.'}
          </p>
          <CategoryForm onSubmit={(name) => run(() => createExpenseCategory(name))} />
        </details>
      )}
    </>
  )
}

type Start = 'paid' | 'ask'
const STARTS = [
  {
    key: 'paid',
    icon: 'expenses',
    hue: 'expenses',
    label: "J'ai déjà payé",
    chosen: "L'achat est déjà fait",
    help: "L'achat est fait : envoyez le reçu.",
  },
  {
    key: 'ask',
    icon: 'send',
    hue: 'finances',
    label: 'Demander une dépense',
    chosen: "Rien n'est encore payé",
    help: "Rien n'est encore payé : demandez l'accord d'abord.",
  },
] as const

/** Premier écran de « Nouvelle dépense » : déjà payé, ou demander l'accord. Le formulaire ne
 * s'affiche qu'une fois ce choix fait ; le rappel en haut permet d'en changer. */
function PaidOrAsk({ children }: { children: (start: Start, head: ReactNode) => ReactNode }) {
  const [start, setStart] = useState<Start | null>(() =>
    window.location.hash === '#demander' ? 'ask' : null,
  )
  const box = useRef<HTMLDivElement>(null)
  // Le bouton cliqué disparaît : le curseur passe au montant, ou revient au choix.
  const moved = useRef(false)
  useEffect(() => {
    if (moved.current) focusField(box.current?.querySelector<HTMLElement>('[data-first]'))
  }, [start])
  const go = (next: Start | null) => {
    moved.current = true
    setStart(next)
    box.current?.closest('dialog')?.scrollTo({ top: 0 })
  }
  const chosen = STARTS.find((s) => s.key === start)
  return (
    <div ref={box}>
      {chosen ? (
        children(
          chosen.key,
          <p className="start-chosen" data-testid="start-chosen" data-start={chosen.key}>
            <Subject name={chosen.icon} hue={chosen.hue} />
            <strong>{chosen.chosen}</strong>
            <button
              type="button"
              className="button secondary"
              onClick={() => go(null)}
              data-testid="start-change"
            >
              Changer
            </button>
          </p>,
        )
      ) : (
        <div className="form">
          <h2>Nouvelle dépense</h2>
          <p>Avez-vous déjà payé ?</p>
          <div className="start-choices">
            {STARTS.map((s, i) => (
              <button
                key={s.key}
                data-first={i === 0 || undefined}
                type="button"
                onClick={() => go(s.key)}
                data-testid={`start-${s.key}`}
              >
                <Subject name={s.icon} hue={s.hue} />
                <span>
                  <strong>{s.label}</strong>
                  <small>{s.help}</small>
                </span>
                <Icon name="chevron" />
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function waitingLead(count: number): string {
  if (count === 0) return "Rien n'attend votre réponse."
  return count === 1
    ? 'Une dépense ou une demande attend un geste de votre part.'
    : `${count} dépenses ou demandes attendent un geste de votre part.`
}

// Les états d'une dépense : chaque carte du haut et chaque bouton de tri montre la même liste.
const FILTERS = {
  all: { label: 'Toutes', keeps: () => true },
  decide: {
    label: 'À valider',
    keeps: (e: ExpenseItem) => e.status === 'submitted' || e.status === 'partially_approved',
  },
  pay: { label: 'À payer', keeps: (e: ExpenseItem) => e.payment_status === 'to_pay' },
  late: { label: 'En retard', keeps: (e: ExpenseItem) => e.payment_status === 'overdue' },
  paid: { label: 'Payées', keeps: (e: ExpenseItem) => e.payment_status === 'paid' },
  month: {
    label: 'Payées ce mois-ci',
    keeps: (e: ExpenseItem) => e.paid_on?.startsWith(isoToday().slice(0, 7)) === true,
  },
  blocked: {
    label: 'Bloquées',
    keeps: (e: ExpenseItem) => e.status === 'blocked' || e.payment_status === 'blocked',
  },
  rejected: { label: 'Refusées', keeps: (e: ExpenseItem) => e.status === 'rejected' },
  cancelled: {
    label: 'Annulées',
    keeps: (e: ExpenseItem) => e.status === 'cancelled' || e.payment_status === 'cancelled',
  },
}
type Filter = keyof typeof FILTERS
const CHIPS: Filter[] = ['all', 'decide', 'pay', 'late', 'paid', 'blocked', 'rejected', 'cancelled']

/** « /expenses#decide » ouvre directement les dépenses à valider (depuis l'accueil). */
function fromAddress(): Filter {
  const key = window.location.hash.slice(1)
  return Object.hasOwn(FILTERS, key) ? (key as Filter) : 'all'
}

function Chips({
  expenses,
  filter,
  onFilter,
}: {
  expenses: ExpenseItem[]
  filter: Filter
  onFilter: (filter: Filter) => void
}) {
  const counted = CHIPS.map((key) => ({
    key,
    count: expenses.filter(FILTERS[key].keeps).length,
  })).filter((chip) => chip.count > 0)
  if (counted.length < 3) return null
  return (
    <div className="chips" role="group" aria-label="Trier les dépenses" data-testid="expense-chips">
      {counted.map(({ key, count }) => (
        <button
          key={key}
          type="button"
          className="chip"
          aria-pressed={filter === key}
          onClick={() => onFilter(key)}
        >
          {FILTERS[key].label} <small>{count}</small>
        </button>
      ))}
    </div>
  )
}

// Trois repères au plus, et seulement s'ils disent quelque chose. Un clic montre ces dépenses.
const CARDS = [
  { key: 'late', icon: 'alert', tone: 'ko', label: 'En retard de paiement' },
  { key: 'decide', icon: 'clock', tone: 'attente', label: 'En attente de validation' },
  { key: 'pay', icon: 'expenses', tone: 'info', label: 'À payer' },
  { key: 'month', icon: 'check', tone: 'ok', label: 'Payées ce mois-ci' },
] as const

function Figures({
  expenses,
  filter,
  onFilter,
}: {
  expenses: ExpenseItem[]
  filter: Filter
  onFilter: (filter: Filter) => void
}) {
  const shown = CARDS.map((card) => ({
    ...card,
    items: expenses.filter(FILTERS[card.key].keeps),
  })).filter((card) => card.items.length > 0)
  if (shown.length === 0) return null
  return (
    <div className="key-figures" data-testid="expense-figures">
      {shown.map((card) => (
        <KeyFigure
          key={card.key}
          icon={card.icon}
          tone={card.tone}
          label={card.label}
          value={formatXaf(card.items.reduce((sum, e) => sum + Number(e.amount_xaf), 0))}
          note={card.items.length === 1 ? '1 dépense' : `${card.items.length} dépenses`}
          open={filter === card.key}
          onOpen={() => onFilter(filter === card.key ? 'all' : card.key)}
          testId={`expense-card-${card.key}`}
        />
      ))}
    </div>
  )
}

// Une dépense par ligne, l'essentiel seulement ; le reste s'ouvre dans le volet.
function ExpenseRows({
  expenses,
  onOpen,
  testId,
  waiting = false,
  pick,
}: {
  expenses: ExpenseItem[]
  onOpen: (id: string) => void
  testId: string
  /** « À traiter » : dit le geste attendu, pas seulement l'état. */
  waiting?: boolean
  /** Cocher pour valider ensemble. */
  pick?: { picked: string[]; onPick: (ids: string[]) => void }
}) {
  const several = pick && expenses.filter((e) => e.can_group).length > 1
  return (
    <ul className="records" data-testid={testId}>
      {expenses.map((e) => (
        <li
          key={e.id}
          className={several ? 'pickable' : undefined}
          data-testid="expense"
          data-status={e.status}
        >
          {several && (
            <label className="pick" hidden={!e.can_group}>
              <input
                type="checkbox"
                aria-label={`Choisir ${e.description}`}
                checked={pick.picked.includes(e.id)}
                onChange={() =>
                  pick.onPick(
                    pick.picked.includes(e.id)
                      ? pick.picked.filter((id) => id !== e.id)
                      : [...pick.picked, e.id],
                  )
                }
                data-testid="expense-pick"
              />
            </label>
          )}
          <button type="button" className="record" onClick={() => onOpen(e.id)}>
            <span className="record-main">
              <strong>{e.description}</strong>
              <span>{e.rationale}</span>
            </span>
            <span className="record-date">{formatDay(e.spent_on)}</span>
            {waiting && !e.can_decide && !e.can_settle && e.mine && e.files === 0 ? (
              <span className="pill attente" data-testid="expense-missing-receipt">
                Reçu à joindre
              </span>
            ) : (
              <ExpenseStatus expense={e} />
            )}
            <span className="amount">{formatXaf(e.amount_xaf)}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

// Finance seule : le moyen de remboursement de l'auteur, affiché à la demande (consultation
// inscrite au journal d'audit).
function Reimbursement({ id }: { id: string }) {
  const [payout, setPayout] = useState<Payout | null>(null)
  const [missing, setMissing] = useState(false)
  async function show() {
    try {
      setPayout(await fetchExpensePayout(id))
    } catch {
      setMissing(true)
    }
  }
  if (missing)
    return (
      <p data-testid="expense-payout-missing">
        <small>Aucun moyen de remboursement saisi par l'employé.</small>
      </p>
    )
  if (!payout)
    return (
      <button
        type="button"
        className="button secondary"
        onClick={() => void show()}
        data-testid="expense-payout-show"
      >
        Voir le moyen de remboursement
      </button>
    )
  return (
    <p data-testid="expense-payout">
      {payout.kind === 'bank'
        ? `Virement · RIB ${payout.rib ?? ''}`
        : `${payout.operator === 'moov' ? 'Moov Money' : 'Airtel Money'} · ${payout.phone ?? ''}`}{' '}
      · {payout.holder}
    </p>
  )
}

function SubmitForm({
  view,
  head,
  onSubmit,
}: {
  view: ExpenseView
  head: ReactNode
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const initial = () => ({
    department_id: view.departments[0]?.id ?? '',
    category_id: view.categories[0]?.id ?? '',
    amount: '',
    currency: 'XAF',
    spent_on: isoToday(),
    description: '',
    rationale: '',
    paid_by: 'company',
    due_on: '',
  })
  const [form, setForm] = useState(initial)
  const [files, setFiles] = useState<File[]>([])
  const [unsent, setUnsent] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })
  const department = view.departments.find((d) => d.id === form.department_id)?.name

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSending(true)
    setUnsent(null)
    try {
      // Avant la dépense : un reçu qui ne part pas se dit, au lieu de tout arrêter sans un mot.
      let file_ids: string[]
      try {
        file_ids = await uploadAll(files)
      } catch (error) {
        setUnsent(uploadFailure(error))
        return
      }
      const ok = await onSubmit({
        ...form,
        amount: form.amount.replace(/\s/g, '').replace(',', '.'),
        due_on: form.due_on || null,
        file_ids,
      })
      if (ok) {
        setForm(initial())
        setFiles([])
      }
    } finally {
      setSending(false)
    }
  }

  const due = (
    <Optional label="Ajouter une date limite de paiement" testId="expense-due-add">
      <DateField
        label="À payer avant le"
        name="due_on"
        min={form.spent_on}
        value={form.due_on}
        onChange={set('due_on')}
      />
    </Optional>
  )
  return (
    <form className="form" onSubmit={submit} data-testid="expense-submit">
      <h2>Dépense déjà payée</h2>
      {view.departments.length === 1 && <p>Pôle {department}</p>}
      {unsent && (
        <p role="alert" className="notice" data-testid="expense-unsent">
          {unsent}
        </p>
      )}
      <Steps
        steps={[
          {
            title: 'Reçu et montant',
            content: (
              <>
                {head}
                <AmountField
                  label="Montant payé"
                  name="amount"
                  value={form.amount}
                  onChange={set('amount')}
                  currency={form.currency}
                  onCurrency={set('currency')}
                />
                <FileDrop
                  files={files}
                  multiple
                  joined="Il sera lu par la finance."
                  onFiles={setFiles}
                  testId="expense-files"
                />
              </>
            ),
          },
          {
            title: 'Détails',
            content: (
              <>
                <label>
                  Description
                  <input
                    required
                    minLength={3}
                    maxLength={500}
                    placeholder="Ex. : plein à la station d'Owendo"
                    value={form.description}
                    onChange={(e) => set('description')(e.target.value)}
                    name="description"
                  />
                </label>
                <label>
                  Pourquoi
                  <input
                    required
                    minLength={3}
                    maxLength={500}
                    placeholder="Ex. : tournée des stations"
                    value={form.rationale}
                    onChange={(e) => set('rationale')(e.target.value)}
                    name="rationale"
                  />
                </label>
                <ShortChoice
                  legend="Catégorie"
                  name="category"
                  value={form.category_id}
                  onChange={set('category_id')}
                  options={view.categories.map((c) => ({ value: c.id, label: c.name }))}
                />
                {view.departments.length > 1 && (
                  <label>
                    Pôle
                    <select
                      value={form.department_id}
                      onChange={(e) => set('department_id')(e.target.value)}
                      name="department"
                    >
                      {view.departments.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <RecentDay
                  label="Date"
                  name="spent_on"
                  value={form.spent_on}
                  onChange={set('spent_on')}
                />
                <Choice
                  legend="Payée par"
                  name="paid_by"
                  cards
                  value={form.paid_by}
                  onChange={set('paid_by')}
                  options={[
                    {
                      value: 'company',
                      label: "L'entreprise",
                      help: 'Payée avec les fonds de TaxiPay.',
                    },
                    { value: 'employee', label: 'Moi', help: 'Note de frais, à me rembourser.' },
                  ]}
                />
                {due}
              </>
            ),
          },
        ]}
        review={{
          title: 'Vérifier',
          content: (
            <Recap
              amount={`${form.amount || '0'} ${form.currency}`}
              note={[
                equivalent(form.amount, form.currency),
                files.length > 0 ? 'reçu joint' : 'sans reçu',
              ]
                .filter(Boolean)
                .join(' · ')}
              facts={[
                ['Description', form.description],
                ['Pourquoi', form.rationale],
                ['Catégorie', view.categories.find((c) => c.id === form.category_id)?.name],
                ['Date', formatDay(form.spent_on)],
                ['Pôle', department],
                ['Payée par', form.paid_by === 'company' ? "L'entreprise" : 'Moi'],
                ['À payer avant le', form.due_on && formatDay(form.due_on)],
              ]}
            />
          ),
        }}
        foot={(back) => (
          <FormFoot
            outcome="Elle partira en validation dès l'enregistrement."
            submit="Enregistrer la dépense"
            busy={sending}
            testId="expense-save"
          >
            {back}
          </FormFoot>
        )}
      />
    </form>
  )
}

function CategoryForm({ onSubmit }: { onSubmit: (name: string) => Promise<boolean> }) {
  const [name, setName] = useState('')
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault()
        void onSubmit(name).then((ok) => ok && setName(''))
      }}
      data-testid="category-create"
    >
      <label>
        Nouvelle catégorie
        <input
          required
          minLength={2}
          maxLength={80}
          value={name}
          onChange={(e) => setName(e.target.value)}
          name="category"
        />
      </label>
      <button type="submit" className="button">
        Ajouter
      </button>
    </form>
  )
}

// Ce qui a été engagé : tous les mois, ou un seul jour par jour.
function Trend({ rows, month }: { rows: Amount[]; month: string | null }) {
  if (month)
    return (
      <section className="panel" data-testid="expense-trend">
        <h2>{formatMonth(month)}</h2>
        <OneMonth rows={rows} month={month} unit="Dépenses" testId="expense-month" />
        <h3>Jour par jour</h3>
        <p className="discreet">Passez sur la courbe pour voir les dépenses de chaque jour.</p>
        <DayLine
          month={month}
          label={`Dépenses approuvées ${of(monthName(month))}, jour par jour`}
          series={[
            {
              label: 'Dépenses',
              tone: 'spending',
              rows: rows
                .filter((r) => r.period.startsWith(month))
                .map((r) => ({ day: r.period, amount: r.amount })),
            },
          ]}
          testId="expense-days"
        />
      </section>
    )
  if (rows.length === 0) return null
  return (
    <section className="panel" data-testid="expense-trend">
      <h2>Tous les mois</h2>
      <AllMonths rows={rows} testId="expense-all" />
      {/* Un seul mois : un point isolé n'apprend rien, le total est écrit au-dessus. */}
      {monthsOf(rows).length > 1 && (
        <MonthLine label="Dépenses approuvées par mois" testId="expense-line" rows={rows} />
      )}
    </section>
  )
}

function Summary({ summary }: { summary: ExpenseSummary }) {
  return (
    <section data-testid="expense-summary">
      <p>Où part l'argent, mois par mois.</p>
      {summary.totals.length === 0 && <p>Aucune dépense approuvée pour le moment.</p>}
      {summary.totals.length > 0 && (
        <div className="panel">
          <MonthLine
            label="Dépenses par mois"
            testId="expense-months"
            rows={summary.totals.map((line) => ({
              period: line.period,
              type: line.category,
              amount: Number(line.total_xaf),
            }))}
          />
        </div>
      )}
      {summary.large.length > 0 && (
        <>
          <h2>Dépenses importantes</h2>
          <p>Au-dessus de {formatXaf(summary.threshold_xaf)}, chacune est expliquée.</p>
          <ul className="rows" data-testid="expense-large">
            {summary.large.map((e, index) => (
              <li key={`${e.spent_on}-${index}`} className="expense">
                <div className="expense-main">
                  <span className="row-title">{e.description}</span>
                  <small>
                    {e.category}, {e.department}, {formatDay(e.spent_on)}
                  </small>
                  <small>Pourquoi : {e.rationale}</small>
                </div>
                <div className="amount">{formatXaf(e.amount_xaf)}</div>
              </li>
            ))}
          </ul>
        </>
      )}
      {summary.totals.length > 0 && (
        <details className="disclosure">
          <summary>Voir chaque montant, par pôle et par type</summary>
          <div className="table-wrap">
            <table className="table" data-testid="expense-totals">
              <thead>
                <tr>
                  <th>Mois</th>
                  <th>Pôle</th>
                  <th>Catégorie</th>
                  <th className="number">Total</th>
                </tr>
              </thead>
              <tbody>
                {summary.totals.map((line) => (
                  <tr key={`${line.period}-${line.department}-${line.category}`}>
                    <td>{formatMonth(line.period.slice(0, 7))}</td>
                    <td>{line.department}</td>
                    <td>{line.category}</td>
                    <td className="number">{formatXaf(line.total_xaf)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  )
}
