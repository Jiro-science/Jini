import { useEffect, useState } from 'react'

import Dialog from '../components/Dialog'
import Icon from '../components/Icon'
import { functionLabel } from '../labels'
import { fetchCard, openDirect, type Contact, type Overview, type PersonCard } from './api'
import { failureOf } from './failure'
import { fullName, statusOf } from './names'
import { Face } from './people'
import Waiting from '../components/Waiting'
import { of } from '../format'

/** Carte de profil : rien de plus que l'annuaire, et ce que nous avons en commun ici. */
export default function ProfileCard({
  person,
  overview,
  online,
  directory,
  onPerson,
  onOpened,
  onClose,
}: {
  person: Contact
  overview: Overview
  online: boolean
  /** La personne qui regarde a accès à l'annuaire. */
  directory: boolean
  onPerson: (id: string) => void
  onOpened: (conversation: string) => void
  onClose: () => void
}) {
  const [card, setCard] = useState<PersonCard | 'failed' | null>(null)
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    fetchCard(person.id).then(
      (found) => current && setCard(found),
      () => current && setCard('failed'),
    )
    return () => {
      current = false
    }
  }, [person.id])

  const known = card && card !== 'failed' ? card : null
  const manager = overview.people.find((p) => p.id === known?.manager)
  const departments = [...new Set(known?.functions.flatMap((f) => f.department ?? []))]
  const shared = known && [
    ...overview.teams.filter((t) => known.teams.includes(t.id)).map((t) => t.name),
    ...overview.conversations.filter((c) => known.common.includes(c.id)).map((c) => c.name),
  ]

  return (
    <Dialog label={`Fiche ${of(fullName(person))}`} onClose={onClose} testId="person-card">
      <div className="form person-card">
        <header>
          <Face person={person} online={online} />
          <div>
            <h2>{fullName(person)}</h2>
            <p className="discreet">
              {person.id === overview.me ? 'Moi' : online ? 'En ligne' : 'Hors ligne'}
            </p>
          </div>
        </header>
        {statusOf(person) && <p className="person-card-status">{statusOf(person)}</p>}
        {card === null && <Waiting />}
        {card === 'failed' && <p>Cette personne n'utilise plus la messagerie.</p>}
        {known && (
          <dl>
            {known.functions.length > 0 && (
              <>
                <dt>{known.functions.length > 1 ? 'Fonctions' : 'Fonction'}</dt>
                <dd>
                  {[...new Set(known.functions.map((f) => functionLabel(f.function)))].join(', ')}
                </dd>
              </>
            )}
            {departments.length > 0 && (
              <>
                <dt>{departments.length > 1 ? 'Pôles' : 'Pôle'}</dt>
                <dd>{departments.join(', ')}</dd>
              </>
            )}
            {manager && (
              <>
                <dt>Responsable</dt>
                <dd>
                  <button
                    type="button"
                    className="person-name"
                    onClick={() => onPerson(manager.id)}
                    data-testid="card-manager"
                  >
                    {fullName(manager)}
                  </button>
                </dd>
              </>
            )}
            {shared && shared.length > 0 && (
              <>
                <dt>En commun</dt>
                <dd data-testid="card-common">{shared.join(' · ')}</dd>
              </>
            )}
          </dl>
        )}
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <div className="actions">
          {known?.can_write && (
            <button
              type="button"
              className="button"
              onClick={() =>
                void openDirect(person.id).then(
                  ({ id }) => onOpened(id),
                  (error: unknown) => setFailure(failureOf(error)),
                )
              }
              data-testid="card-write"
            >
              <Icon name="messages" />
              Envoyer un message
            </button>
          )}
          {directory && (
            <a className="button secondary" href="/directory">
              Annuaire
            </a>
          )}
        </div>
      </div>
    </Dialog>
  )
}
