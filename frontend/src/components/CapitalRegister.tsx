import { useState } from 'react'

import {
  actOnMovement,
  changeReport,
  postReportMessage,
  reportLine,
  verifyLine,
  type CapitalMovement,
  type CapitalReport,
  type CapitalView,
} from '../api'
import { formatDay, formatMoment, formatOriginal, formatXaf } from '../format'
import { useKeptState } from '../navigation'
import { circuitTone, MOVEMENT_STATUS, MOVEMENT_TYPES } from '../labels'
import CircuitActions from './CircuitActions'
import DeedButton from './DeedButton'
import Receipts from './Receipts'
import ReasonForm from './ReasonForm'
import { matches } from '../matches'
import { counted } from '../filters'
import { Choice } from './Fields'
import Filters, { SortLink } from './Filters'
import { MoreButton, type Sort } from './ListTools'
import { RecordRow, RecordSheet } from './Records'

type Run = (action: () => Promise<unknown>) => Promise<boolean>
const COUNT = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const shares = (count: number) => `${COUNT.format(count)} ${count > 1 ? 'actions' : 'action'}`

const PAGE = 12
const MOVEMENT_SORTS: Sort<CapitalMovement>[] = [
  {
    key: 'recent',
    label: 'Les plus récents',
    compare: (a, b) => b.occurred_on.localeCompare(a.occurred_on),
  },
  {
    key: 'old',
    label: 'Les plus anciens',
    compare: (a, b) => a.occurred_on.localeCompare(b.occurred_on),
  },
  { key: 'shares', label: "Nombre d'actions", compare: (a, b) => b.shares - a.shares },
]

// Les états qui attendent un geste restent affichés, même à zéro.
const MOVEMENT_KINDS: {
  key: string
  label: string
  always?: boolean
  keeps: (m: CapitalMovement) => boolean
}[] = [
  { key: 'proposed', label: 'À valider', always: true, keeps: (m) => m.status === 'proposed' },
  {
    key: 'validated',
    label: "En délai d'opposition",
    always: true,
    keeps: (m) => m.status === 'validated',
  },
  { key: 'effective', label: 'Effectifs', always: true, keeps: (m) => m.status === 'effective' },
  { key: 'contested', label: 'Contestés', keeps: (m) => m.contested },
  { key: 'suspended', label: 'Suspendus', keeps: (m) => m.status === 'suspended' },
  { key: 'rejected', label: 'Refusés', keeps: (m) => m.status === 'rejected' },
  { key: 'cancelled', label: 'Annulés', keeps: (m) => m.status === 'cancelled' },
]

const REPORT_KINDS: Record<string, string> = {
  dispute: 'Contestation',
  error: 'Erreur',
  omission: 'Oubli',
}

/** Le registre : une ligne par mouvement, les gestes du circuit dans la fiche. */
export function Movements({
  view,
  founder,
  canWrite,
  failure,
  run,
}: {
  view: CapitalView
  founder: boolean
  canWrite: boolean
  failure: string | null
  run: Run
}) {
  const [openId, setOpenId] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [only, setOnly] = useState('all')
  const [sort, setSort] = useState('recent')
  const [shown, setShown] = useKeptState('shown', PAGE)
  const names = new Map(view.positions.map((p) => [p.shareholder_id, p.name]))
  const open = view.movements.find((m) => m.id === openId)
  if (view.movements.length === 0) return <p>Aucun mouvement.</p>
  const kinds = MOVEMENT_KINDS.filter(({ always, keeps }) => always || view.movements.some(keeps))
  const chosen = kinds.find((k) => k.key === only)
  const compare = (MOVEMENT_SORTS.find((s) => s.key === sort) ?? MOVEMENT_SORTS[0])?.compare
  const found = view.movements
    .filter((m) => !chosen || chosen.keeps(m))
    .filter((m) =>
      matches(
        `${names.get(m.shareholder_id) ?? ''} ${MOVEMENT_TYPES[m.type] ?? ''} ${m.rationale}`,
        search,
      ),
    )
    .toSorted(compare)
  const status = (m: CapitalMovement) =>
    m.contested
      ? { label: 'Contesté', tone: 'ko', testId: 'movement-status' }
      : {
          label: MOVEMENT_STATUS[m.status] ?? m.status,
          tone: circuitTone(m.status),
          testId: 'movement-status',
        }
  return (
    <div className="panel">
      <Filters
        search={search}
        onSearch={(value) => (setSearch(value), setShown(PAGE))}
        placeholder="Chercher : personne, type"
        choices={counted(view.movements, 'Tous', kinds)}
        value={chosen?.key ?? 'all'}
        onChoose={(key) => (setOnly(key), setShown(PAGE))}
        label="Filtrer par état"
        testId="movement-filters"
      >
        <SortLink sorts={MOVEMENT_SORTS} value={sort} onSort={setSort} testId="movement-sort" />
      </Filters>
      <ul className="records" data-testid="capital-movements">
        {found.slice(0, shown).map((m) => (
          <RecordRow
            key={m.id}
            testId="capital-movement"
            title={MOVEMENT_TYPES[m.type] ?? m.type}
            note={names.get(m.shareholder_id) ?? m.rationale}
            date={formatDay(m.occurred_on)}
            status={status(m)}
            amount={m.shares > 0 ? shares(m.shares) : formatXaf(m.amount_xaf)}
            onOpen={() => setOpenId(m.id)}
          />
        ))}
      </ul>
      {found.length === 0 && <p>Aucun mouvement ne correspond.</p>}
      <MoreButton left={found.length - shown} onMore={() => setShown(shown + PAGE)} />
      {open && (
        <RecordSheet
          key={open.id}
          testId="movement-sheet"
          title={MOVEMENT_TYPES[open.type] ?? open.type}
          amount={open.shares > 0 ? shares(open.shares) : undefined}
          status={status(open)}
          failure={failure}
          onClose={() => setOpenId(null)}
          facts={[
            [open.type === 'share_transfer' ? 'Reçoit' : 'Associé', names.get(open.shareholder_id)],
            ['Cède', open.from_shareholder_id && names.get(open.from_shareholder_id)],
            [
              'Montant',
              formatXaf(open.amount_xaf) +
                (open.currency === 'EUR'
                  ? ` (${formatOriginal(open.amount_original, 'EUR')})`
                  : ''),
            ],
            ['Prix par action', open.unit_price && formatXaf(open.unit_price)],
            ['Date', formatDay(open.occurred_on)],
            ['Échéance de libération', open.due_date && formatDay(open.due_date)],
            ['Pourquoi', open.rationale],
            [
              'Opposition',
              open.objection_until && `Possible jusqu'au ${formatMoment(open.objection_until)}`,
            ],
            [
              open.status === 'rejected' ? 'Refusé par' : 'Opposition de',
              open.refusal && `${open.refusal.by}, le ${formatMoment(open.refusal.at)}`,
            ],
            ['Motif', open.refusal?.reason],
            [
              'Suite',
              open.status === 'suspended' &&
                'Une décision du registre lève la suspension ou annule le mouvement.',
            ],
            ['Bloqué', open.blocked && 'Personne ne peut le valider. Les fondateurs sont alertés.'],
          ]}
          actions={<MovementActions movement={open} founder={founder} run={run} />}
        >
          {(view.detail || open.mine) && (
            <Receipts module="capital/movements" id={open.id} count={open.file_ids.length} />
          )}
          {open.type === 'share_transfer' && canWrite && (
            <div className="actions">
              <DeedButton code="acte_cession" sourceId={open.id} label="Créer l'acte de cession" />
              <DeedButton
                code="ordre_mouvement"
                sourceId={open.id}
                label="Créer l'ordre de mouvement"
              />
            </div>
          )}
        </RecordSheet>
      )}
    </div>
  )
}

function MovementActions({
  movement: m,
  founder,
  run,
}: {
  movement: CapitalMovement
  founder: boolean
  run: Run
}) {
  const [reporting, setReporting] = useState(false)
  const [kind, setKind] = useState('dispute')
  if (m.can_validate || m.can_oppose)
    return (
      <CircuitActions
        canValidate={m.can_validate}
        canOppose={m.can_oppose}
        testId="movement"
        onAct={(action, reason) => run(() => actOnMovement(m.id, action, reason))}
      />
    )
  if (m.status !== 'effective' || !(m.mine || founder)) return null
  if (reporting)
    return (
      <>
        <div className="form">
          <Choice
            legend="Que signalez-vous ?"
            name="report-kind"
            value={kind}
            onChange={setKind}
            options={Object.entries(REPORT_KINDS).map(([value, label]) => ({ value, label }))}
          />
        </div>
        <ReasonForm
          label="Expliquez en une phrase"
          name="reason"
          submit="Signaler"
          testId="movement-report-submit"
          onBack={() => setReporting(false)}
          onSubmit={(reason) => run(() => reportLine(m.id, kind, reason))}
        />
      </>
    )
  return (
    <div className="actions">
      <button
        type="button"
        className="button secondary"
        data-testid="movement-report"
        onClick={() => setReporting(true)}
      >
        Signaler un problème
      </button>
      {m.mine && !m.verified_by_me && (
        <button
          type="button"
          className="button"
          data-testid="movement-verify"
          onClick={() => void run(() => verifyLine(m.id))}
        >
          Cette ligne est juste
        </button>
      )}
      {m.mine && m.verified_by_me && (
        <span className="pill ok" data-testid="movement-verified">
          Vérifiée par vous
        </span>
      )}
    </div>
  )
}

const REPORT_STATUS: Record<string, { label: string; tone: string }> = {
  open: { label: 'Ouvert', tone: 'attente' },
  under_review: { label: 'En examen', tone: 'info' },
  resolved: { label: 'Résolu', tone: 'ok' },
  rejected: { label: 'Rejeté', tone: 'ko' },
}
type Answer = { label: string; submit: string; act: (reason: string) => Promise<void> }

/** Signalements d'une ligne du registre : l'échange et sa conclusion, dans la fiche. */
export function Reports({
  reports,
  failure,
  run,
}: {
  reports: CapitalReport[]
  failure: string | null
  run: Run
}) {
  const [openId, setOpenId] = useState<string | null>(null)
  const open = reports.find((r) => r.id === openId)
  const status = (r: CapitalReport) => REPORT_STATUS[r.status] ?? { label: r.status }
  return (
    <section data-testid="capital-reports">
      <h2>Signalements</h2>
      <div className="panel">
        <ul className="records">
          {reports.map((r) => (
            <RecordRow
              key={r.id}
              testId="capital-report"
              title={REPORT_KINDS[r.kind] ?? r.kind}
              note={r.reason}
              status={status(r)}
              onOpen={() => setOpenId(r.id)}
            />
          ))}
        </ul>
      </div>
      {open && (
        <RecordSheet
          key={open.id}
          testId="report-sheet"
          title={REPORT_KINDS[open.kind] ?? open.kind}
          status={status(open)}
          failure={failure}
          onClose={() => setOpenId(null)}
          facts={[
            ['Signalé par', open.author],
            ['Explication', open.reason],
            [
              'Traité par',
              open.to_decision_register
                ? 'Personne ne peut le traiter : à porter au registre des décisions.'
                : open.handler,
            ],
          ]}
          actions={<ReportActions report={open} run={run} />}
        >
          {open.messages.length > 0 && (
            <ul className="lines">
              {open.messages.map((m, i) => (
                <li key={i}>
                  <span>{m.author}</span>
                  <span>{m.body}</span>
                </li>
              ))}
            </ul>
          )}
        </RecordSheet>
      )}
    </section>
  )
}

function ReportActions({ report: r, run }: { report: CapitalReport; run: Run }) {
  const [answer, setAnswer] = useState<Answer | null>(null)
  const alive = r.status === 'open' || r.status === 'under_review'
  if (answer)
    return (
      <ReasonForm
        label={answer.label}
        name="reason"
        submit={answer.submit}
        testId="report-submit"
        onBack={() => setAnswer(null)}
        onSubmit={(reason) => run(() => answer.act(reason))}
      />
    )
  const choices: (Answer | false)[] = [
    alive && {
      label: 'Votre réponse',
      submit: 'Répondre',
      act: (body) => postReportMessage(r.id, body),
    },
    r.can_handle && {
      label: 'Pourquoi le rejeter ?',
      submit: 'Rejeter',
      act: (reason) => changeReport(r.id, 'rejected', reason),
    },
    r.can_handle && {
      label: 'Comment est-ce résolu ?',
      submit: 'Résoudre',
      act: (reason) => changeReport(r.id, 'resolved', reason),
    },
  ]
  return (
    <div className="actions">
      {choices.map(
        (c) =>
          c && (
            <button
              key={c.submit}
              type="button"
              className="button secondary"
              onClick={() => setAnswer(c)}
            >
              {c.submit}
            </button>
          ),
      )}
      {r.can_handle && r.status === 'open' && (
        <button
          type="button"
          className="button"
          onClick={() => void run(() => changeReport(r.id, 'under_review'))}
        >
          Prendre en examen
        </button>
      )}
    </div>
  )
}
