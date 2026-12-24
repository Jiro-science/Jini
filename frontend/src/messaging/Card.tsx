import Icon, { type IconName } from '../components/Icon'
import { expenseLabel } from '../expenseState'
import { formatXaf } from '../format'
import { OBJECTIVE_LABELS, VAULT_LABELS } from '../labels'
import type { CardContent, CardKind } from './api'
import { cardPath } from './share'

const KINDS: Record<CardKind, { label: string; icon: IconName }> = {
  expense: { label: 'Dépense', icon: 'expenses' },
  document: { label: 'Document', icon: 'documents' },
  objective: { label: 'Objectif', icon: 'check' },
}

function detail({ kind, detail: code }: CardContent): string {
  if (kind === 'expense') return expenseLabel(code)
  return (kind === 'document' ? VAULT_LABELS : OBJECTIVE_LABELS)[code] ?? ''
}

/** Carte d'une fiche de Jini : le serveur ne remplit `content` que pour qui la voit déjà. */
export default function Card({ content }: { content: CardContent | null }) {
  if (!content)
    return (
      <p className="message-card closed" data-testid="card-closed">
        <Icon name="lock" />
        Élément réservé : vous n'y avez pas accès.
      </p>
    )
  const { label, icon } = KINDS[content.kind]
  return (
    <a
      className="message-card"
      href={cardPath(content.kind, content.id)}
      data-testid="card"
      data-kind={content.kind}
    >
      <Icon name={icon} />
      <span>
        <small>{[label, detail(content)].filter(Boolean).join(' · ')}</small>
        <strong>{content.title}</strong>
        {content.amount_xaf !== null && <span>{formatXaf(content.amount_xaf)}</span>}
      </span>
    </a>
  )
}
