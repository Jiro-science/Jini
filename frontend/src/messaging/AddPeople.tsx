import { useState } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import SearchBox from '../components/SearchBox'
import { extendConversation, type Overview } from './api'
import { PeopleChoice } from './people'

/** Ajouter des personnes à une conversation à deux : un nouveau groupe, avec ou sans l'historique.
 * La conversation à deux ne change pas. */
export default function AddPeople({
  overview,
  conversation,
  other,
  otherName,
  onClose,
  onOpened,
}: {
  overview: Overview
  conversation: string
  other: string
  otherName: string
  onClose: () => void
  onOpened: (group: string) => void
}) {
  const [chosen, setChosen] = useState<string[]>([])
  const [query, setQuery] = useState('')
  const [share, setShare] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const candidates = overview.people.filter(
    (p) => p.member && p.id !== overview.me && p.id !== other,
  )

  async function submit() {
    setBusy(true)
    setFailure(null)
    try {
      onOpened((await extendConversation(conversation, chosen, share)).id)
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.reason
          ? error.reason
          : "Ce n'est pas passé. Réessayez dans un instant.",
      )
      setBusy(false)
    }
  }

  return (
    <Dialog label="Ajouter des personnes" onClose={onClose} testId="add-people">
      <div className="form new-conversation">
        <h2>Ajouter des personnes</h2>
        <p>
          Un nouveau groupe est créé avec {otherName} et les personnes choisies. Votre conversation
          à deux reste comme elle est.
        </p>
        <SearchBox
          label="Chercher une personne"
          value={query}
          onChange={setQuery}
          testId="people-search"
        />
        <PeopleChoice people={candidates} chosen={chosen} query={query} onChange={setChosen} />
        <fieldset className="history-choice">
          <legend>Historique</legend>
          <label className="check">
            <input
              type="radio"
              name="history"
              checked={!share}
              onChange={() => setShare(false)}
              data-testid="history-none"
            />
            Sans l'historique
          </label>
          <label className="check">
            <input
              type="radio"
              name="history"
              checked={share}
              onChange={() => setShare(true)}
              data-testid="history-shared"
            />
            Avec l'historique de notre conversation
          </label>
          {share && (
            <p className="discreet">
              Tout le groupe pourra relire vos messages jusqu'à maintenant, sans y répondre, et
              verra que vous les avez partagés.
            </p>
          )}
        </fieldset>
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <button
          type="button"
          className="button"
          disabled={chosen.length === 0 || busy}
          onClick={() => void submit()}
          data-testid="add-people-send"
        >
          Créer le groupe
        </button>
      </div>
    </Dialog>
  )
}
