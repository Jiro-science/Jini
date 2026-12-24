import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  CHANGE_EVENT,
  changeKeptTeam,
  fetchKeptTeams,
  openKeptTeam,
  type KeptTeam,
  type KeptTeams as View,
} from '../api'
import { show } from '../memory'
import { FormFoot } from './Fields'
import FilteredList from './FilteredList'
import NewItem from './NewItem'
import { RecordRow, RecordSheet } from './Records'
import Waiting from './Waiting'

// Les équipes communes manuelles, tenues par l'administrateur technique (ADR-0062) : leur nom et
// leurs membres seulement, jamais un canal ni un message, et jamais pour s'y ajouter.

function failureOf(error: unknown): string {
  if (error instanceof ApiError && error.reason) return error.reason
  return "Ce n'est pas passé. Réessayez dans un instant."
}

const stateOf = (team: KeptTeam) =>
  team.closed ? { label: 'Fermée' } : { label: 'Ouverte', tone: 'ok' }

const count = (total: number) => `${total} membre${total > 1 ? 's' : ''}`

export default function KeptTeams({ me }: { me: string }) {
  const [view, setView] = useState<View | null>(null)
  const [failed, setFailed] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    const read = () =>
      show(() => fetchKeptTeams(controller.signal), setView).catch(() => {
        if (!controller.signal.aborted) setFailed(true)
      })
    void read()
    window.addEventListener(CHANGE_EVENT, read)
    return () => {
      controller.abort()
      window.removeEventListener(CHANGE_EVENT, read)
    }
  }, [])

  async function act(action: () => Promise<void>): Promise<boolean> {
    if (busy) return false
    setBusy(true)
    setFailure(null)
    try {
      await action()
      return true
    } catch (error) {
      setFailure(failureOf(error))
      return false
    } finally {
      setBusy(false)
    }
  }

  // Lui-même n'est jamais proposé : un propriétaire de l'équipe l'ajoute.
  const others = (view?.people ?? []).filter((p) => p.id !== me)
  const nameOf = (id: string) => view?.people.find((p) => p.id === id)?.name ?? 'Ancien compte'
  const chosen = view?.teams.find((t) => t.id === open)

  return (
    <section className="panel" data-testid="kept-teams">
      <header className="panel-head">
        <h2>Équipes de la messagerie</h2>
        <NewItem label="Nouvelle équipe" testId="kept-team-new" failure={failure} secondary>
          {(closing) => (
            <form
              className="form"
              onSubmit={(event) => {
                event.preventDefault()
                const data = new FormData(event.currentTarget)
                void closing(() =>
                  act(() => openKeptTeam(String(data.get('name')), String(data.get('owner')))),
                )()
              }}
              data-testid="kept-team-form"
            >
              <h2>Nouvelle équipe</h2>
              <label>
                Nom
                <input name="name" required maxLength={80} />
              </label>
              <label>
                Propriétaire
                <PersonSelect name="owner" people={others} />
              </label>
              <FormFoot
                outcome="Cette personne tiendra l'équipe et ses canaux. Vous n'en serez pas membre."
                submit="Créer l'équipe"
                busy={busy}
              />
            </form>
          )}
        </NewItem>
      </header>
      <p className="discreet">
        Leur nom et leurs membres seulement : les conversations restent entre leurs membres.
      </p>
      {failed && !view && <p role="alert">Les équipes ne se chargent pas. Réessayez.</p>}
      {!failed && !view && <Waiting />}
      {view?.teams.length === 0 && <p>Aucune équipe pour le moment.</p>}
      {view && view.teams.length > 0 && (
        <FilteredList
          rows={view.teams}
          text={(team) => team.name}
          placeholder="Chercher une équipe"
          all="Toutes"
          kinds={[
            { key: 'open', label: 'Ouvertes', keeps: (team) => !team.closed },
            { key: 'closed', label: 'Fermées', keeps: (team) => team.closed },
          ]}
          label="Filtrer les équipes"
          testId="kept-teams-filters"
        >
          {(team) => (
            <RecordRow
              key={team.id}
              testId="kept-team"
              title={team.name}
              note={count(team.members.length)}
              status={stateOf(team)}
              onOpen={() => {
                setFailure(null)
                setOpen(team.id)
              }}
            />
          )}
        </FilteredList>
      )}
      {chosen && (
        <RecordSheet
          testId="kept-team-sheet"
          title={chosen.name}
          status={stateOf(chosen)}
          facts={[]}
          failure={failure}
          onClose={() => setOpen(null)}
          actions={
            <button
              type="button"
              className="button secondary"
              disabled={busy}
              onClick={() =>
                void act(() => changeKeptTeam(chosen.id, 'closed', { closed: !chosen.closed }))
              }
              data-testid="kept-team-close"
            >
              {chosen.closed ? "Rouvrir l'équipe" : "Fermer l'équipe"}
            </button>
          }
        >
          <NameForm
            key={chosen.name}
            team={chosen}
            busy={busy}
            onSave={(name) => void act(() => changeKeptTeam(chosen.id, 'name', { name }))}
          />
          <h3>{count(chosen.members.length)}</h3>
          <ul className="member-lines">
            {chosen.members.map((member) => (
              <li key={member.id} data-testid="kept-member">
                <span>
                  <strong>{nameOf(member.id)}</strong>
                  {member.owner && <small>Propriétaire</small>}
                </span>
                {member.id !== me && (
                  <button
                    type="button"
                    className="link-button"
                    disabled={busy}
                    onClick={() =>
                      void act(() =>
                        changeKeptTeam(chosen.id, 'owners', {
                          person_id: member.id,
                          owner: !member.owner,
                        }),
                      )
                    }
                    data-testid="kept-owner"
                  >
                    {member.owner ? 'Ne plus être propriétaire' : 'Nommer propriétaire'}
                  </button>
                )}
                <button
                  type="button"
                  className="link-button"
                  disabled={busy}
                  aria-label={`Retirer ${nameOf(member.id)}`}
                  onClick={() =>
                    void act(() =>
                      changeKeptTeam(chosen.id, 'members/remove', { person_id: member.id }),
                    )
                  }
                  data-testid="kept-remove"
                >
                  Retirer
                </button>
              </li>
            ))}
          </ul>
          {!chosen.closed && (
            <AddForm
              key={chosen.members.length}
              people={others.filter((p) => !chosen.members.some((m) => m.id === p.id))}
              busy={busy}
              onAdd={(person_id) =>
                void act(() => changeKeptTeam(chosen.id, 'members', { person_id }))
              }
            />
          )}
        </RecordSheet>
      )}
    </section>
  )
}

function PersonSelect({ name, people }: { name: string; people: View['people'] }) {
  return (
    <select name={name} required defaultValue="">
      <option value="" disabled>
        Choisir…
      </option>
      {people.map((person) => (
        <option key={person.id} value={person.id}>
          {person.name}
        </option>
      ))}
    </select>
  )
}

function NameForm({
  team,
  busy,
  onSave,
}: {
  team: KeptTeam
  busy: boolean
  onSave: (name: string) => void
}) {
  const [name, setName] = useState(team.name)
  function submit(event: FormEvent) {
    event.preventDefault()
    onSave(name.trim())
  }
  return (
    <form className="form inline-form" onSubmit={submit} data-testid="kept-name-form">
      <label>
        Nom de l'équipe
        <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} />
      </label>
      {name.trim() !== '' && name.trim() !== team.name && (
        <button className="button secondary" disabled={busy}>
          Renommer
        </button>
      )}
    </form>
  )
}

function AddForm({
  people,
  busy,
  onAdd,
}: {
  people: View['people']
  busy: boolean
  onAdd: (person: string) => void
}) {
  if (people.length === 0) return null
  return (
    <form
      className="form inline-form"
      onSubmit={(event) => {
        event.preventDefault()
        onAdd(String(new FormData(event.currentTarget).get('person')))
      }}
      data-testid="kept-add-form"
    >
      <label>
        Ajouter une personne
        <PersonSelect name="person" people={people} />
      </label>
      <button className="button secondary" disabled={busy}>
        Ajouter
      </button>
    </form>
  )
}
