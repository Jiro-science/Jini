import { useState, type FormEvent } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import { Choice, FormFoot } from '../components/Fields'
import { extendConversation, type Overview } from './api'
import { PeopleField } from './people'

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
  const [share, setShare] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const candidates = overview.people.filter(
    (p) => p.member && p.id !== overview.me && p.id !== other,
  )

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (chosen.length === 0 || busy) return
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
      <form className="form new-conversation" onSubmit={(event) => void submit(event)}>
        <h2>Ajouter des personnes</h2>
        <p>Un nouveau groupe naît, avec {otherName} et les personnes choisies.</p>
        <PeopleField
          label="Personnes"
          people={candidates}
          chosen={chosen}
          onChange={setChosen}
          first
        />
        <Choice
          legend="Historique"
          name="history"
          cards
          options={[
            { value: 'none', label: "Sans l'historique", help: 'Le groupe part de zéro' },
            {
              value: 'shared',
              label: "Avec l'historique",
              help: "Tout le groupe relit vos messages jusqu'à maintenant, sans y répondre, et voit que vous les avez partagés",
            },
          ]}
          value={share ? 'shared' : 'none'}
          onChange={(next) => setShare(next === 'shared')}
          testId="history-choice"
        />
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <FormFoot
          outcome={`Un nouveau groupe de ${chosen.length + 2} personnes ; votre conversation à deux ne change pas.`}
          submit="Créer le groupe"
          busy={busy}
          missing={chosen.length === 0 && 'Choisissez au moins une personne.'}
          testId="add-people-send"
        />
      </form>
    </Dialog>
  )
}
