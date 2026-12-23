import { useState } from 'react'

import Dialog from '../components/Dialog'
import {
  addParticipant,
  changeState,
  removeParticipant,
  renameGroup,
  setChannelOwner,
  type Contact,
  type Detail,
  type Line,
  type Overview,
} from './api'
import { formatWhen } from './dates'
import CloseChannel from './CloseChannel'
import { failureOf } from './failure'
import ForMe from './ForMe'
import { fullName, statusOf } from './names'
import { PersonFace, PersonName } from './people'
import { summary } from './mentions'

/** Détails d'une conversation : mes réglages, les fils que je suis, les personnes. */
export default function DetailsPanel({
  line,
  detail,
  overview,
  people,
  online,
  nameOf,
  onClose,
  onThread,
  onTopics,
  onLeft,
  onChanged,
}: {
  line: Line
  detail: Detail
  overview: Overview
  people: ReadonlyMap<string, Contact>
  online: ReadonlySet<string>
  nameOf: (id: string) => string
  onClose: () => void
  onThread: (root: string) => void
  onTopics: () => void
  onLeft: () => void
  onChanged: () => void
}) {
  const [failure, setFailure] = useState<string | null>(null)
  const [adding, setAdding] = useState('')
  const [share, setShare] = useState(false)
  const known = line.named ? line.name : ''
  const [name, setName] = useState(known)
  const [leaving, setLeaving] = useState(false)
  const team = overview.teams.find((t) => t.id === line.team_id)
  const canChange = detail.can_change
  // L'historique d'une conversation à deux ne s'ouvre que par l'une des deux personnes.
  const mayShare =
    !line.private &&
    (!detail.shared || [detail.shared.by, detail.shared.other].includes(overview.me))
  // Un canal privé réunit des membres de son équipe.
  const others = overview.people.filter(
    (p) =>
      p.member &&
      !detail.participants.includes(p.id) &&
      (!line.private || team?.members.includes(p.id)),
  )

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      onChanged()
      return true
    } catch (error) {
      setFailure(failureOf(error))
      return false
    }
  }

  return (
    <Dialog label="Détails de la conversation" variant="panel" onClose={onClose} testId="details">
      <div className="sheet">
        <div className="sheet-body conversation-details">
          <h2>{line.name}</h2>
          {team && <p className="discreet">{team.name}</p>}
          {failure && (
            <p className="notice" role="alert">
              {failure}
            </p>
          )}

          <ForMe line={line} run={run} />
          <button
            type="button"
            onClick={() =>
              void run(() => changeState(line.id, { unread: true })).then((ok) => ok && onLeft())
            }
            data-testid="detail-unread"
          >
            Marquer comme non lue
          </button>

          {line.kind === 'channel' && (
            <button type="button" onClick={onTopics} data-testid="detail-topics">
              Tous les sujets
            </button>
          )}

          {detail.threads.length > 0 && (
            <section>
              <h3>Fils que je suis</h3>
              <ul className="pinned-list">
                {detail.threads.map((m) => (
                  <li key={m.id}>
                    <button type="button" onClick={() => onThread(m.id)} data-testid="my-thread">
                      <strong>{nameOf(m.author_id)}</strong>{' '}
                      <small>{m.thread && formatWhen(m.thread.last_at)}</small>
                      {m.thread && m.thread.unread > 0 && (
                        <span className="pill attente">Nouveau</span>
                      )}
                      <span>{summary(m, nameOf)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {detail.can_change && line.kind === 'group' && (
            <form
              onSubmit={(event) => {
                event.preventDefault()
                void run(() => renameGroup(line.id, name))
              }}
            >
              <label>
                Nom du groupe
                <input
                  required
                  maxLength={80}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  name="group-name"
                />
              </label>
              {name.trim() !== known && (
                <button type="submit">{known ? 'Renommer' : 'Donner ce nom'}</button>
              )}
            </form>
          )}

          <section>
            <h3>Personnes ({detail.participants.length})</h3>
            {canChange && (
              <form
                className="add-person"
                onSubmit={(event) => {
                  event.preventDefault()
                  void run(() =>
                    addParticipant(line.id, adding, (mayShare && share) || line.private),
                  ).then((ok) => ok && setAdding(''))
                }}
              >
                <label>
                  Ajouter une personne
                  <select
                    required
                    value={adding}
                    onChange={(event) => setAdding(event.target.value)}
                    data-testid="add-person"
                  >
                    <option value="">Choisir</option>
                    {others.map((p) => (
                      <option key={p.id} value={p.id}>
                        {fullName(p)}
                      </option>
                    ))}
                  </select>
                </label>
                {mayShare && (
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={share}
                      onChange={(event) => setShare(event.target.checked)}
                      data-testid="share-history"
                    />
                    Lui montrer les anciens messages
                  </label>
                )}
                {adding && (
                  <button type="submit" className="button" data-testid="add-person-send">
                    Ajouter
                  </button>
                )}
              </form>
            )}
            <ul className="participants">
              {detail.participants.map((id) => (
                <li key={id} data-testid="participant">
                  <PersonFace person={people.get(id)} online={online.has(id)} />
                  <span>
                    <PersonName
                      id={id}
                      name={id === overview.me ? `${nameOf(id)} (moi)` : nameOf(id)}
                    />
                    <small className="person-status">
                      {[detail.owners.includes(id) && 'Propriétaire', statusOf(people.get(id))]
                        .filter(Boolean)
                        .join(' · ')}
                    </small>
                  </span>
                  {canChange && line.private && !line.closed && (
                    <button
                      type="button"
                      onClick={() =>
                        void run(() => setChannelOwner(line.id, id, !detail.owners.includes(id)))
                      }
                      data-testid={detail.owners.includes(id) ? 'owner-remove' : 'owner-add'}
                    >
                      {detail.owners.includes(id) ? 'Redevient membre' : 'Nommer propriétaire'}
                      <span className="sr-only"> : {nameOf(id)}</span>
                    </button>
                  )}
                  {canChange && id !== overview.me && (
                    <button
                      type="button"
                      onClick={() => void run(() => removeParticipant(line.id, id))}
                      data-testid="remove-person"
                    >
                      Retirer
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </section>

          {detail.can_close && (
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

          {(line.kind === 'group' || line.private) && (
            <section>
              {leaving ? (
                <>
                  <p>
                    {line.private
                      ? 'Vous ne pourrez plus lire ce canal, sauf si on vous y invite à nouveau.'
                      : 'Vous ne pourrez plus lire ce groupe, sauf si on vous y ajoute à nouveau.'}
                  </p>
                  <div className="actions">
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => setLeaving(false)}
                    >
                      Rester
                    </button>
                    <button
                      type="button"
                      className="button danger"
                      onClick={() =>
                        void run(() => removeParticipant(line.id, overview.me)).then(
                          (ok) => ok && onLeft(),
                        )
                      }
                      data-testid="leave-confirm"
                    >
                      {line.private ? 'Quitter le canal' : 'Quitter le groupe'}
                    </button>
                  </div>
                </>
              ) : (
                <button type="button" onClick={() => setLeaving(true)} data-testid="leave">
                  {line.private ? 'Quitter le canal' : 'Quitter le groupe'}
                </button>
              )}
            </section>
          )}
        </div>
      </div>
    </Dialog>
  )
}
