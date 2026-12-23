import { useState } from 'react'

import type { CapitalPosition, CapitalView, Contribution, ContributionStage } from '../api'
import { area, smooth, type Point } from '../curve'
import { formatDay, formatMonth, formatXaf } from '../format'
import { MOVEMENT_TYPES } from '../labels'
import { personColor } from '../people-colors'
import Bars from './Bars'
import Donut from './Donut'
import { matches } from '../matches'
import { ListTools, MoreButton, type Sort } from './ListTools'
import Receipts from './Receipts'
import { RecordSheet } from './Records'
import { useWidth } from './useWidth'

// Tableau de bord du capital (SPEC §6.B, ADR-0049) : d'abord la répartition de l'entreprise, puis
// les actionnaires, puis les phases. Chaque liste se cherche, se trie et s'allonge à la demande :
// elle reste lisible avec beaucoup d'actionnaires et de phases.

const COUNT = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
// La fine insécable (U+202F) manque à la police de Jini : espace insécable ordinaire.
const count = (value: number) => COUNT.format(value).replaceAll('\u202f', '\u00a0')
const percent = (value: string | number) =>
  `${Number(value).toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} %`
// L'anneau garde sept parts nommées ; les suivantes sont réunies.
const SLICES = 7
const PEOPLE = 8
const PHASES = 3
const IN_PHASE = 6

export type Stages = { everyone: boolean; stages: ContributionStage[] } | null

// --- Vue d'ensemble -------------------------------------------------------------------------

export function Overview({ view }: { view: CapitalView }) {
  const holders = view.positions.filter((p) => p.shares > 0).toSorted((a, b) => b.shares - a.shares)
  if (holders.length === 0) return null
  const named = holders.length > SLICES + 1 ? holders.slice(0, SLICES) : holders
  const others = holders.slice(named.length)
  const slices = named.map((p) => ({
    key: p.shareholder_id,
    label: p.name,
    value: percent(p.percent),
    part: Number(p.percent) / 100,
    color: personColor(p.rank),
  }))
  if (others.length > 0) {
    const part = others.reduce((sum, p) => sum + Number(p.percent), 0)
    slices.push({
      key: 'others',
      label: `${others.length} autres actionnaires`,
      value: percent(part),
      part: part / 100,
      color: 'person-other',
    })
  }
  return (
    <section className="panel overview" data-testid="capital-overview">
      <figure>
        <figcaption>Qui détient l'entreprise</figcaption>
        <Donut
          testId="chart-donut"
          center={count(view.total_shares)}
          caption="actions"
          slices={slices}
        />
      </figure>
      {view.history.length > 0 && (
        <Evolution
          steps={daily(view.history)}
          caption="Nombre d'actions dans le temps"
          testId="chart-evolution"
        />
      )}
    </section>
  )
}

const HEIGHT = 200
const LEFT = 52
const RIGHT = 20
const TOP = 24
const BOTTOM = 28
const SHORT_DAY = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium' })
const DAY = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long' })

/** Un point par jour : plusieurs effets du même jour n'en font qu'un. */
function daily(history: CapitalView['history']): Step[] {
  const days = new Map<string, Step>()
  for (const h of history) {
    const date = new Date(h.at)
    days.set(date.toDateString(), { time: date.getTime(), total: h.total_shares })
  }
  return [...days.values()].sort((a, b) => a.time - b.time)
}

type Step = { time: number; total: number }

function Evolution({ steps, caption, testId }: { steps: Step[]; caption: string; testId: string }) {
  const { ref, width } = useWidth<HTMLElement>(460)
  const [now] = useState(Date.now)
  const start = steps[0]?.time ?? 0
  // La courbe va jusqu'à aujourd'hui : le total n'a pas bougé depuis le dernier effet.
  const end = Math.max(now, start + 1)
  const max = Math.max(...steps.map((s) => s.total), 1)
  const x = (t: number) => LEFT + ((t - start) / (end - start)) * (width - LEFT - RIGHT)
  const y = (v: number) => HEIGHT - BOTTOM - (v / max) * (HEIGHT - TOP - BOTTOM)
  const last = steps.at(-1)
  // Le nombre d'actions ne change qu'à une date précise : la courbe reste plate, puis monte en
  // douceur juste avant le changement, sans laisser croire à une hausse lente.
  const points: Point[] = []
  steps.forEach((s, i) => {
    const before = steps[i - 1]
    const ramp = before ? Math.min((s.time - before.time) * 0.5, (end - start) * 0.12) : 0
    if (before && ramp > 0) points.push([x(s.time - ramp), y(before.total)])
    points.push([x(s.time), y(s.total)])
  })
  if (last) points.push([x(end), y(last.total)])
  return (
    <figure ref={ref}>
      <figcaption>{caption}</figcaption>
      <svg width={width} height={HEIGHT} role="img" aria-label={caption} data-testid={testId}>
        {[0, max / 2, max].map((value) => (
          <g key={value}>
            <line x1={LEFT} x2={width} y1={y(value)} y2={y(value)} className="axis" />
            <text x={LEFT - 10} y={y(value) + 4} className="chart-label" textAnchor="end">
              {count(value)}
            </text>
          </g>
        ))}
        <path d={area(points, y(0))} className="area" />
        <path d={smooth(points)} className="line serie-1-stroke" fill="none" />
        {steps.map((s, i) => {
          const before = steps[i - 1]?.total
          const change = before === undefined ? s.total : s.total - before
          const late = x(s.time) > width - 130
          return (
            <g key={s.time} className="mark">
              <title>{`${DAY.format(new Date(s.time))} : ${count(s.total)} actions`}</title>
              <circle cx={x(s.time)} cy={y(s.total)} r={5} className="serie-1 point" />
              <text
                x={x(s.time) + (late ? -4 : i === 0 ? 4 : 0)}
                y={y(s.total) - 12}
                className="chart-value"
                textAnchor={late ? 'end' : i === 0 ? 'start' : 'middle'}
              >
                {change > 0 && i > 0 ? `+${count(change)}` : count(change)}
              </text>
            </g>
          )
        })}
        <text x={LEFT} y={HEIGHT - 6} className="chart-label">
          {(width < 400 ? SHORT_DAY : DAY).format(new Date(start))}
        </text>
        <text x={width - 2} y={HEIGHT - 6} className="chart-label" textAnchor="end">
          Aujourd'hui
        </text>
      </svg>
    </figure>
  )
}

// --- Actionnaires ---------------------------------------------------------------------------

function paidStatus(p: CapitalPosition) {
  if (p.remaining_xaf === null) return null
  return Number(p.remaining_xaf) > 0
    ? { label: `Reste ${formatXaf(p.remaining_xaf)}`, tone: 'attente' }
    : { label: 'Tout est versé', tone: 'ok' }
}

const PEOPLE_SORTS: Sort<CapitalPosition>[] = [
  { key: 'share', label: 'Part du capital', compare: (a, b) => b.shares - a.shares },
  { key: 'name', label: 'Nom', compare: (a, b) => a.name.localeCompare(b.name, 'fr') },
  {
    key: 'left',
    label: 'Reste à verser',
    compare: (a, b) => Number(b.remaining_xaf ?? 0) - Number(a.remaining_xaf ?? 0),
  },
]

export function Shareholders({
  view,
  stages,
  sort,
  onSort,
}: {
  view: CapitalView
  stages: Stages
  sort: string
  onSort: (key: string) => void
}) {
  const [search, setSearch] = useState('')
  const [shown, setShown] = useState(PEOPLE)
  const [openId, setOpenId] = useState<string | null>(null)
  const compare = (PEOPLE_SORTS.find((s) => s.key === sort) ?? PEOPLE_SORTS[0])?.compare
  const found = view.positions.filter((p) => matches(p.name, search)).toSorted(compare)
  const open = view.positions.find((p) => p.shareholder_id === openId)
  const many = view.positions.length > PEOPLE
  return (
    <section className="panel" id="actionnaires" data-testid="capital-positions">
      <div className="section-head">
        <h2>Actionnaires ({view.positions.length})</h2>
        <ListTools
          search={search}
          onSearch={many ? (value) => (setSearch(value), setShown(PEOPLE)) : undefined}
          placeholder="Chercher un actionnaire"
          sorts={PEOPLE_SORTS}
          sort={sort}
          onSort={onSort}
        />
      </div>
      <p className="discreet">
        Cliquez sur une personne pour voir ses apports et ses justificatifs.
      </p>
      <ul className="holders">
        {found.slice(0, shown).map((p) => {
          const status = paidStatus(p)
          return (
            <li key={p.shareholder_id} data-testid="capital-position">
              <button type="button" className="person" onClick={() => setOpenId(p.shareholder_id)}>
                <i className={`swatch ${personColor(p.rank)}`} aria-hidden="true" />
                <span className="person-who">
                  <strong>{p.name}</strong>
                  <small>{count(p.shares)} actions</small>
                </span>
                <span className="person-share">
                  <strong>{percent(p.percent)}</strong>
                  <i aria-hidden="true">
                    <b
                      className={personColor(p.rank)}
                      style={{ width: `${Math.min(Number(p.percent), 100)}%` }}
                    />
                  </i>
                </span>
                {status && <span className={`pill ${status.tone}`}>{status.label}</span>}
              </button>
            </li>
          )
        })}
      </ul>
      {found.length === 0 && <p>Personne ne correspond.</p>}
      <MoreButton left={found.length - shown} onMore={() => setShown(shown + PEOPLE)} />
      {open && (
        <Person position={open} view={view} stages={stages} onClose={() => setOpenId(null)} />
      )}
    </section>
  )
}

const PAID: Record<string, string> = { capital_payment: 'Versement' }

/** Ses actions dans le temps, à partir de ses mouvements effectifs (comme la répartition). */
function personSteps(view: CapitalView, id: string): Step[] {
  let total = 0
  const steps: Step[] = []
  for (const m of view.movements
    .filter((m) => m.status === 'effective' && m.shares > 0)
    .toSorted((a, b) => a.occurred_on.localeCompare(b.occurred_on))) {
    const change = m.shareholder_id === id ? m.shares : m.from_shareholder_id === id ? -m.shares : 0
    if (change === 0) continue
    total += change
    const time = new Date(`${m.occurred_on}T12:00:00`).getTime()
    const last = steps.at(-1)
    if (last && last.time === time) last.total = total
    else steps.push({ time, total })
  }
  return steps
}

function Person({
  position: p,
  view,
  stages,
  onClose,
}: {
  position: CapitalPosition
  view: CapitalView
  stages: Stages
  onClose: () => void
}) {
  const mine = (stages?.stages ?? [])
    .map((stage) => ({
      stage,
      who: stage.contributions.find((c) => c.shareholder_id === p.shareholder_id),
    }))
    .filter((row): row is { stage: ContributionStage; who: Contribution } => row.who !== undefined)
  const paidMax = Math.max(...mine.map((row) => Number(row.who.paid_xaf)), 1)
  const promised = Number(p.subscribed_xaf ?? 0)
  const paid = Math.min(Number(p.paid_xaf ?? 0), promised)
  return (
    <RecordSheet
      testId="position-sheet"
      title={p.name}
      amount={`${count(p.shares)} actions`}
      status={paidStatus(p) ?? { label: 'Actionnaire', tone: 'info' }}
      failure={null}
      onClose={onClose}
      facts={[
        ['Part du capital', percent(p.percent)],
        ['Promis (souscrit)', p.subscribed_xaf && formatXaf(p.subscribed_xaf)],
        ['Versé (libéré)', p.paid_xaf && formatXaf(p.paid_xaf)],
        ['Reste à verser', Number(p.remaining_xaf ?? 0) > 0 && formatXaf(p.remaining_xaf ?? 0)],
        ['Prochaine échéance', p.next_due && formatDay(p.next_due)],
      ]}
      actions={
        (view.detail || p.shareholder_id === view.my_shareholder_id) && (
          <a className="button secondary" href={`/fiche?id=${p.shareholder_id}`}>
            Ouvrir sa fiche
          </a>
        )
      }
    >
      <section className="person-charts">
        {personSteps(view, p.shareholder_id).length > 1 && (
          <Evolution
            steps={personSteps(view, p.shareholder_id)}
            caption="Ses actions dans le temps"
            testId="person-evolution"
          />
        )}
        <h3>Part du capital</h3>
        <Bars
          rows={[
            {
              key: 'share',
              label: `${count(p.shares)} actions sur ${count(view.total_shares)}`,
              value: percent(p.percent),
              part: Number(p.percent) / 100,
              color: personColor(p.rank),
            },
          ]}
        />
        {promised > 0 && (
          <>
            <h3>Versé sur ce qui est promis</h3>
            <i className="paid-bar" aria-hidden="true">
              <b className="done" style={{ flexGrow: paid }} />
              <b className="left" style={{ flexGrow: promised - paid }} />
            </i>
            <p className="discreet">
              {formatXaf(paid)} versés sur {formatXaf(promised)} promis
            </p>
          </>
        )}
        {mine.length > 0 && (
          <>
            <h3>Apports par phase</h3>
            <Bars
              testId="person-phases"
              rows={mine.map(({ stage, who }) => ({
                key: stage.key,
                label: stage.title ?? 'Hors levée',
                value: formatXaf(who.paid_xaf),
                part: Number(who.paid_xaf) / paidMax,
                color: personColor(p.rank),
              }))}
            />
          </>
        )}
      </section>
      {mine.flatMap(({ stage, who }) =>
        who.payments.map((payment) => (
          <section key={payment.id} className="payment" data-testid="payment">
            <h3>
              {PAID[payment.type] ?? MOVEMENT_TYPES[payment.type]}, {formatXaf(payment.amount_xaf)}
            </h3>
            <p>
              {stage.title ?? 'Hors levée'}, le {formatDay(payment.occurred_on)}.{' '}
              {payment.rationale}
            </p>
            <Receipts module="capital/movements" id={payment.id} count={payment.files} />
          </section>
        )),
      )}
    </RecordSheet>
  )
}

// --- Phases ---------------------------------------------------------------------------------

function proofs(who: Contribution): { label: string; tone: string } {
  const missing = who.payments.filter((p) => p.files === 0).length
  if (who.payments.length === 0) return { label: 'Rien de versé', tone: 'attente' }
  if (missing > 0) return { label: 'Justificatif manquant', tone: 'attente' }
  return { label: 'Justifié', tone: 'ok' }
}

const PHASE_SORTS: Sort<ContributionStage>[] = [
  {
    key: 'recent',
    label: 'Les plus récentes',
    compare: (a, b) => b.started_on.localeCompare(a.started_on),
  },
  {
    key: 'old',
    label: 'Les plus anciennes',
    compare: (a, b) => a.started_on.localeCompare(b.started_on),
  },
  {
    key: 'amount',
    label: 'Montant versé',
    compare: (a, b) => Number(b.paid_xaf ?? 0) - Number(a.paid_xaf ?? 0),
  },
  {
    key: 'missing',
    label: 'Justificatifs manquants',
    compare: (a, b) => unproven([b]) - unproven([a]),
  },
]

/** Versements sans justificatif, sur une ou plusieurs phases. */
function unproven(stages: ContributionStage[]): number {
  return stages
    .flatMap((s) => s.contributions)
    .flatMap((c) => c.payments)
    .filter((p) => p.files === 0).length
}

/** Ce qui demande un geste, en tête du tableau de bord ; chaque ligne mène à sa liste. */
export function Watch({
  view,
  stages,
  onOwed,
  onUnproven,
}: {
  view: CapitalView
  stages: Stages
  onOwed: () => void
  onUnproven: () => void
}) {
  const pending = view.movements.filter(
    (m) => m.status === 'proposed' || m.status === 'validated' || m.contested,
  ).length
  const owed = view.positions.filter((p) => Number(p.remaining_xaf ?? 0) > 0)
  const due = owed.reduce((sum, p) => sum + Number(p.remaining_xaf), 0)
  const missing = stages ? unproven(stages.stages) : 0
  if (pending + owed.length + missing === 0) return null
  return (
    <ul className="watch" data-testid="capital-watch">
      {pending > 0 && (
        <li>
          <a href="/capital/registre">
            <span className="pill attente">{pending}</span>{' '}
            {pending > 1 ? 'mouvements en cours' : 'mouvement en cours'} dans le registre
          </a>
        </li>
      )}
      {owed.length > 0 && (
        <li>
          <button type="button" className="link-button" onClick={onOwed}>
            <span className="pill attente">{owed.length}</span>{' '}
            {owed.length > 1 ? 'personnes doivent' : 'personne doit'} encore {formatXaf(due)}
          </button>
        </li>
      )}
      {missing > 0 && (
        <li>
          <button type="button" className="link-button" onClick={onUnproven}>
            <span className="pill attente">{missing}</span>{' '}
            {missing > 1 ? 'versements sans justificatif' : 'versement sans justificatif'}
          </button>
        </li>
      )}
    </ul>
  )
}

type Open = { stage: ContributionStage; who: Contribution }

export function Phases({
  stages,
  sort,
  onSort,
}: {
  stages: Stages
  sort: string
  onSort: (key: string) => void
}) {
  const [search, setSearch] = useState('')
  const [shown, setShown] = useState(PHASES)
  const [open, setOpen] = useState<Open | null>(null)
  if (!stages || stages.stages.length === 0) return null
  const compare = (PHASE_SORTS.find((s) => s.key === sort) ?? PHASE_SORTS[0])?.compare
  const found = stages.stages
    .filter((s) => matches(`${s.title ?? 'Hors levée'} ${s.program ?? ''} ${s.why ?? ''}`, search))
    .toSorted(compare)
  return (
    <section id="phases" data-testid="contributions">
      <div className="section-head">
        <h2>{stages.everyone ? 'Les apports, phase par phase' : 'Vos apports, phase par phase'}</h2>
        <ListTools
          search={search}
          onSearch={
            stages.stages.length > PHASES
              ? (value) => (setSearch(value), setShown(PHASES))
              : undefined
          }
          placeholder="Chercher une phase"
          sorts={PHASE_SORTS}
          sort={sort}
          onSort={onSort}
        />
      </div>
      <div className="stages">
        {found.slice(0, shown).map((stage) => (
          <Stage key={stage.key} stage={stage} onOpen={(who) => setOpen({ stage, who })} />
        ))}
      </div>
      {found.length === 0 && <p>Aucune phase ne correspond.</p>}
      <MoreButton
        left={found.length - shown}
        onMore={() => setShown(shown + PHASES)}
        label="Voir plus de phases"
      />
      {open && <Detail {...open} onClose={() => setOpen(null)} />}
    </section>
  )
}

function Stage({
  stage,
  onOpen,
}: {
  stage: ContributionStage
  onOpen: (who: Contribution) => void
}) {
  const [expanded, setExpanded] = useState(false)
  const [shown, setShown] = useState(IN_PHASE)
  const total = Number(stage.paid_xaf ?? 0)
  const people = stage.contributions.toSorted((a, b) => Number(b.paid_xaf) - Number(a.paid_xaf))
  const missing = people.filter((c) => proofs(c).tone !== 'ok').length
  return (
    <article className="panel stage" data-testid="contribution-stage">
      <header>
        <div>
          <h3>{stage.title ?? 'Hors levée'}</h3>
          <p className="discreet">
            {[formatMonth(stage.started_on.slice(0, 7)), stage.why].filter(Boolean).join('. ')}
          </p>
        </div>
        {stage.paid_xaf !== null && (
          <p className="stage-total">
            <strong>{formatXaf(total)}</strong>
            <small>
              versés par {people.length} {people.length > 1 ? 'personnes' : 'personne'}
            </small>
          </p>
        )}
      </header>
      {total > 0 && people.length > 1 && (
        <div className="stage-bar" aria-hidden="true">
          {bar(people).map((part) => (
            <i key={part.key} className={part.color} style={{ flexGrow: part.amount }} />
          ))}
        </div>
      )}
      <div className="stage-foot">
        <span className={`pill ${missing > 0 ? 'attente' : 'ok'}`}>
          {missing > 0
            ? `${missing} ${missing > 1 ? 'apports à justifier' : 'apport à justifier'}`
            : 'Tous les apports sont justifiés'}
        </span>
        <button
          type="button"
          className="link-button"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
          data-testid="stage-toggle"
        >
          {expanded ? 'Masquer le détail' : 'Voir le détail'}
        </button>
      </div>
      {expanded && (
        <>
          <ul>
            {people.slice(0, shown).map((c) => (
              <li key={c.shareholder_id} data-testid="contribution">
                <button type="button" className="contribution" onClick={() => onOpen(c)}>
                  <i className={`swatch ${personColor(c.rank)}`} aria-hidden="true" />
                  <span className="contribution-who">
                    <strong>{c.name}</strong>
                    <small>
                      {c.shares > 0 && `${COUNT.format(c.shares)} actions`}
                      {Number(c.remaining_xaf) > 0 &&
                        `, reste ${formatXaf(c.remaining_xaf)} à verser`}
                    </small>
                  </span>
                  <span className="contribution-part">
                    {c.percent !== null && `${Number(c.percent).toLocaleString('fr-FR')} %`}
                  </span>
                  <span className={`pill ${proofs(c).tone}`}>{proofs(c).label}</span>
                  <span className="amount">{formatXaf(c.paid_xaf)}</span>
                </button>
              </li>
            ))}
          </ul>
          <MoreButton left={people.length - shown} onMore={() => setShown(shown + IN_PHASE)} />
        </>
      )}
    </article>
  )
}

/** Les plus gros apports chacun dans sa couleur, les suivants réunis en un seul morceau gris. */
function bar(people: Contribution[]): { key: string; color: string; amount: number }[] {
  const paid = people.filter((c) => Number(c.paid_xaf) > 0)
  const named = paid.length > SLICES + 1 ? paid.slice(0, SLICES) : paid
  const rest = paid.slice(named.length).reduce((sum, c) => sum + Number(c.paid_xaf), 0)
  const parts = named.map((c) => ({
    key: c.shareholder_id,
    color: personColor(c.rank),
    amount: Number(c.paid_xaf),
  }))
  return rest > 0 ? [...parts, { key: 'others', color: 'person-other', amount: rest }] : parts
}

function Detail({ stage, who, onClose }: Open & { onClose: () => void }) {
  return (
    <RecordSheet
      testId="contribution-sheet"
      title={who.name}
      amount={formatXaf(who.paid_xaf)}
      status={proofs(who)}
      failure={null}
      onClose={onClose}
      facts={[
        ['Phase', stage.title ?? 'Hors levée'],
        ['Programme', stage.program],
        ['Part des apports', who.percent && `${Number(who.percent).toLocaleString('fr-FR')} %`],
        ['Actions', who.shares > 0 && COUNT.format(who.shares)],
        ['Promis (souscrit)', Number(who.promised_xaf) > 0 && formatXaf(who.promised_xaf)],
        ['Reste à verser', Number(who.remaining_xaf) > 0 && formatXaf(who.remaining_xaf)],
      ]}
    >
      {who.payments.map((p) => (
        <section key={p.id} className="payment" data-testid="payment">
          <h3>
            {PAID[p.type] ?? MOVEMENT_TYPES[p.type]}, {formatXaf(p.amount_xaf)}
          </h3>
          <p>
            Le {formatDay(p.occurred_on)}. {p.rationale}
          </p>
          <Receipts module="capital/movements" id={p.id} count={p.files} />
        </section>
      ))}
    </RecordSheet>
  )
}
