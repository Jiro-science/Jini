import { useEffect, useState } from 'react'

import { fetchVault, type VaultDocument } from '../api'
import Dialog from '../components/Dialog'
import { FormFoot } from '../components/Fields'
import Icon from '../components/Icon'
import SearchBox from '../components/SearchBox'
import { VAULT_LABELS } from '../labels'
import { matches } from '../search'
import { sendMessage, type Message } from './api'
import { failureOf } from './failure'
import Waiting from '../components/Waiting'

/**
 * « Depuis Jini » : un document du coffre-fort, parmi ceux que la personne voit déjà. Le message ne
 * porte qu'un lien : chaque lecteur passe par ses propres droits, relus par le serveur (RG-40).
 */
export default function FromVault({
  conversation,
  onSent,
  onClose,
}: {
  conversation: string
  onSent: (message: Message) => void
  onClose: () => void
}) {
  const [documents, setDocuments] = useState<VaultDocument[] | null>(null)
  const [query, setQuery] = useState('')
  const [chosen, setChosen] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchVault(controller.signal).then(
      (view) => setDocuments(view.documents),
      (error: unknown) => !controller.signal.aborted && setFailure(failureOf(error)),
    )
    return () => controller.abort()
  }, [])

  async function submit() {
    if (!chosen) return
    setBusy(true)
    setFailure(null)
    try {
      onSent(await sendMessage(conversation, { body: '', card: { kind: 'document', id: chosen } }))
    } catch (error) {
      setFailure(failureOf(error))
      setBusy(false)
    }
  }

  const shown = documents?.filter((d) => matches(query, d.title))
  return (
    <Dialog label="Depuis Jini" onClose={onClose} testId="from-vault">
      <div className="form from-vault">
        <h2>Depuis Jini</h2>
        <p className="discreet">
          Un lien vers le document part dans la conversation. Seules les personnes qui le voient
          déjà dans le coffre-fort pourront l'ouvrir.
        </p>
        <SearchBox
          label="Chercher un document"
          value={query}
          onChange={setQuery}
          testId="vault-search"
        />
        {!documents && !failure && <Waiting />}
        {shown?.length === 0 && (
          <p>
            {documents?.length === 0
              ? 'Aucun document du coffre-fort ne vous est ouvert.'
              : 'Aucun document à ce nom.'}
          </p>
        )}
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void submit()
          }}
        >
          <div className="vault-choice" role="radiogroup" aria-label="Document">
            {shown?.map((d) => (
              <label key={d.id} className="vault-option" data-testid="vault-option">
                <input
                  type="radio"
                  name="vault-document"
                  value={d.id}
                  checked={chosen === d.id}
                  onChange={() => setChosen(d.id)}
                />
                <Icon name="document" />
                <span>
                  <strong>{d.title}</strong>
                  <small>{VAULT_LABELS[d.category] ?? d.category}</small>
                </span>
              </label>
            ))}
          </div>
          {failure && (
            <p className="notice" role="alert">
              {failure}
            </p>
          )}
          <FormFoot
            submit="Envoyer"
            busy={busy}
            missing={!chosen && 'Choisissez un document.'}
            testId="vault-send"
          />
        </form>
      </div>
    </Dialog>
  )
}
