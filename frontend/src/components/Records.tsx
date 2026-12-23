import type { ReactNode } from 'react'

import Dialog from './Dialog'
import Icon, { type IconName } from './Icon'
import type { CardKind } from '../messaging/api'
import ShareButton from '../messaging/ShareButton'

type Status = { label: string; tone?: string; testId?: string }

/** Une fiche sur une ligne : l'essentiel seulement. Un clic ouvre le détail. */
export function RecordRow({
  testId,
  title,
  note,
  dateLabel,
  date,
  status,
  amount,
  icon,
  action,
  extra,
  onOpen,
}: {
  testId: string
  title: string
  note?: string | null
  /** Ce que dit la date : « Acquis le », « Prochaine échéance ». */
  dateLabel?: string
  date?: ReactNode
  status: Status
  amount?: ReactNode
  icon?: IconName
  /** Le geste attendu, à côté de la ligne : on l'ouvre sans passer par la fiche. */
  action?: ReactNode
  /** Sous la note : un avancement. */
  extra?: ReactNode
  onOpen: () => void
}) {
  return (
    <li data-testid={testId} className={action ? 'with-action' : undefined}>
      <button type="button" className="record" onClick={onOpen}>
        {icon && (
          <span className="record-icon">
            <Icon name={icon} />
          </span>
        )}
        <span className="record-main">
          <strong>{title}</strong>
          {note && <span>{note}</span>}
          {extra}
        </span>
        {date && (
          <span className="record-date">
            {dateLabel && <small>{dateLabel}</small>}
            {date}
          </span>
        )}
        <span className={`pill ${status.tone ?? ''}`} data-testid={status.testId}>
          {status.label}
        </span>
        {amount && <span className="amount">{amount}</span>}
      </button>
      {action}
    </li>
  )
}

/** Volet de détail : les faits, ce qui s'y rattache, et les gestes possibles en bas. */
export function RecordSheet({
  testId,
  title,
  amount,
  status,
  facts,
  failure,
  onClose,
  children,
  actions,
  share,
}: {
  testId: string
  title: string
  amount?: string
  status: Status
  facts: [string, ReactNode][]
  failure: string | null
  onClose: () => void
  children?: ReactNode
  actions?: ReactNode
  /** Fiche que l'on peut partager par une carte. */
  share?: { kind: CardKind; id: string }
}) {
  return (
    <Dialog label={title} variant="panel" onClose={onClose} testId={testId}>
      <div className="sheet">
        <div className="sheet-body">
          <h2>{title}</h2>
          {amount && <p className="sheet-amount">{amount}</p>}
          <span className={`pill ${status.tone ?? ''}`}>{status.label}</span>
          {failure && <p role="alert">{failure}</p>}
          <dl className="details">
            {facts.map(
              ([label, value]) =>
                value && (
                  <div key={label} className="fact">
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ),
            )}
          </dl>
          {children}
          {share && <ShareButton {...share} />}
        </div>
        {actions && <div className="sheet-actions">{actions}</div>}
      </div>
    </Dialog>
  )
}

/** Une ligne qui s'ouvre si la personne peut la modifier, sinon une simple ligne. */
export function Row({
  editable,
  onOpen,
  testId,
  children,
}: {
  editable: boolean
  onOpen: () => void
  testId: string
  children: ReactNode
}) {
  if (!editable) return <div className="setting">{children}</div>
  return (
    <button type="button" className="setting" onClick={onOpen} data-testid={testId}>
      {children}
      <Icon name="chevron" />
    </button>
  )
}
