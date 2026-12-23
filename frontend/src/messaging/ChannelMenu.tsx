import { useEffect, useState } from 'react'

import Dialog from '../components/Dialog'
import { fetchDetail, type Line } from './api'
import CloseChannel from './CloseChannel'
import { failureOf } from './failure'
import ForMe from './ForMe'

/** « … » à côté d'un canal : mes réglages, et le fermer pour un propriétaire. */
export default function ChannelMenu({
  line,
  onClose,
  onChanged,
}: {
  line: Line
  onClose: () => void
  onChanged: () => Promise<unknown>
}) {
  const [canClose, setCanClose] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    // Sans réponse, le canal ne propose simplement pas de se fermer.
    fetchDetail(line.id).then(
      (detail) => setCanClose(detail.can_close),
      () => undefined,
    )
  }, [line.id])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      await onChanged()
      return true
    } catch (error) {
      setFailure(failureOf(error))
      return false
    }
  }

  return (
    <Dialog label={`Réglages du canal ${line.name}`} onClose={onClose} testId="channel-menu">
      <div className="form conversation-details">
        <h2>{line.name}</h2>
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <ForMe line={line} run={run} />
        {canClose && (
          <section>
            <h3>Pour tout le monde</h3>
            <CloseChannel
              channel={line.id}
              name={line.name}
              closed={line.closed}
              restricted={line.private}
              run={run}
            />
          </section>
        )}
      </div>
    </Dialog>
  )
}
