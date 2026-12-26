import { hush, useNotice } from '../toast'
import Icon from './Icon'

/** Le petit message d'un geste réussi : cinq secondes, ou jusqu'à ce qu'on le ferme. */
export default function Toast() {
  const notice = useNotice()
  return (
    // Toujours présent : un lecteur d'écran n'annonce que ce qui change dans une zone déjà là.
    <div className="toast-place" aria-live="polite">
      {notice && (
        <div key={notice.id} className="toast" data-testid="toast">
          <Icon name="check" />
          <p>{notice.text}</p>
          <button type="button" aria-label="Fermer ce message" onClick={hush}>
            <Icon name="close" />
          </button>
        </div>
      )}
    </div>
  )
}
