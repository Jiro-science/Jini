import { useState } from 'react'

import { ApiError } from '../api'
import Dialog from '../components/Dialog'
import {
  addMember,
  addParticipant,
  changeState,
  removeMember,
  removeParticipant,
  renameGroup,
  type Contact,
  type Detail,
  type Line,
  type Message,
  type Overview,
} from './api'
import { formatWhen } from './dates'
import { fullName, statusOf } from './names'
import { Face } from './people'
import { summary } from './mentions'

/** Détails d'une conversation : mes réglages, messages épinglés, personnes. */
export default function DetailsPanel({
  line,
  detail,
  overview,
  people,
  online,
  nameOf,
  onClose,
  onJump,
  onThread,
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
  onJump: (message: Message) => void
  onThread: (root: string) => void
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
  // Une équipe commune se gère depuis son canal « Général ».
  const managed = team?.kind === 'shared' && team.can_manage && line.general ? team : null
  const canChange = detail.can_change || managed !== null
  const others = overview.people.filter((p) => p.member && !detail.participants.includes(p.id))

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      onChanged()
      return true
    } catch (error) {
      setFailure(
        error instanceof ApiError && error.reason
          ? error.reason
          : "Ce n'est pas passé. Réessayez dans un instant.",
      )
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

          <section>
            <h3>Pour moi</h3>
            <label className="check">
              <input
                type="checkbox"
                checked={line.muted}
                onChange={() => void run(() => changeState(line.id, { muted: !line.muted }))}
                data-testid="detail-muted"
              />
              Sourdine : aucune notification
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={line.pinned}
                onChange={() => void run(() => changeState(line.id, { pinned: !line.pinned }))}
                data-testid="detail-pinned"
              />
              Garder en haut de ma liste
            </label>
            <button
              type="button"
              onClick={() =>
                void run(() => changeState(line.id, { unread: true })).then((ok) => ok && onLeft())
              }
              data-testid="detail-unread"
            >
              Marquer comme non lue
            </button>
          </section>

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

          {detail.pinned.length > 0 && (
            <section>
              <h3>Messages épinglés</h3>
              <ul className="pinned-list">
                {detail.pinned.map((m) => (
                  <li key={m.id}>
                    <button type="button" onClick={() => onJump(m)} data-testid="pinned-message">
                      <strong>{nameOf(m.author_id)}</strong> <small>{formatWhen(m.at)}</small>
                      <span>{summary(m, nameOf)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {detail.can_change && (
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
                    managed
                      ? addMember(managed.id, adding)
                      : addParticipant(line.id, adding, share),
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
                {!managed && (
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
                  <Face person={people.get(id)} online={online.has(id)} />
                  <span>
                    {id === overview.me ? `${nameOf(id)} (moi)` : nameOf(id)}
                    <small className="person-status">{statusOf(people.get(id))}</small>
                  </span>
                  {canChange && id !== overview.me && (
                    <button
                      type="button"
                      onClick={() =>
                        void run(() =>
                          managed ? removeMember(managed.id, id) : removeParticipant(line.id, id),
                        )
                      }
                      data-testid="remove-person"
                    >
                      Retirer
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </section>

          {line.kind === 'group' && (
            <section>
              {leaving ? (
                <>
                  <p>Vous ne pourrez plus lire ce groupe, sauf si on vous y ajoute à nouveau.</p>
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
                      Quitter le groupe
                    </button>
                  </div>
                </>
              ) : (
                <button type="button" onClick={() => setLeaving(true)} data-testid="leave">
                  Quitter le groupe
                </button>
              )}
            </section>
          )}
        </div>
      </div>
    </Dialog>
  )
}
