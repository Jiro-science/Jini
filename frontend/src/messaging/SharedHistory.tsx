import Dialog from '../components/Dialog'
import { fetchShared, type Detail } from './api'
import { formatDate } from './dates'
import { PastMessages } from './Former'
import { of } from '../format'

/** Historique d'une conversation à deux, ouvert au groupe : on le relit, sans y répondre. */
export default function SharedHistory({
  group,
  shared,
  nameOf,
  me,
  onClose,
}: {
  group: string
  shared: NonNullable<Detail['shared']>
  nameOf: (id: string) => string
  me: string
  onClose: () => void
}) {
  return (
    <Dialog label="Historique partagé" variant="panel" onClose={onClose} testId="shared-history">
      <div className="sheet">
        <div className="sheet-body conversation-details">
          <h2>Historique partagé</h2>
          <p>
            Conversation {of(nameOf(shared.by))} et {nameOf(shared.other)}, jusqu'au{' '}
            {formatDate(shared.at)}. Vous pouvez la relire, pas y répondre.
          </p>
          <PastMessages
            load={(before) => fetchShared(group, before)}
            nameOf={nameOf}
            me={me}
            canReport={false}
          />
        </div>
      </div>
    </Dialog>
  )
}
