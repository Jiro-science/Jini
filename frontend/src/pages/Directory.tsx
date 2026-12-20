import { useEffect, useState } from 'react'

import Avatar from '../components/Avatar'
import DepartureForm from '../components/DepartureForm'
import NewItem from '../components/NewItem'
import { EmployeeForm, SignupLinkForm } from '../components/PeopleForms'
import OrgChart from '../components/OrgChart'
import {
  fetchAccount,
  fetchDepartments,
  fetchDirectory,
  NotSignedInError,
  type Department,
  type Person,
} from '../api'
import { functionLabel as label } from '../labels'
import Help from '../components/Help'
import { matches } from '../search'
import PageHeader from '../components/PageHeader'

type State =
  | { type: 'loading' }
  | { type: 'ready'; people: Person[]; departments: Department[]; may: readonly string[] }
  | { type: 'signed-out' }
  | { type: 'error' }

function fullName(person: Person): string {
  return `${person.given_name} ${person.family_name}`
}

export default function Directory() {
  const [state, setState] = useState<State>({ type: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([
      fetchDirectory(controller.signal),
      fetchDepartments(controller.signal),
      fetchAccount(controller.signal).catch(() => null),
    ])
      .then(([people, departments, account]) =>
        setState({
          type: 'ready',
          people,
          departments,
          may: account?.permissions ?? [],
        }),
      )
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
      })
    return () => controller.abort()
  }, [])

  return (
    <main className="page">
      <PageHeader
        title="Annuaire"
        help={<Help section="annuaire" />}
        lead="Qui fait quoi chez TaxiPay."
        action={
          state.type === 'ready' && (
            <div className="actions">
              {state.may.includes('people.offboard') && (
                <NewItem label="Départ d'un collaborateur" testId="departure-new" secondary>
                  {() => <DepartureForm people={state.people} />}
                </NewItem>
              )}
              {state.may.includes('shareholders.register') && (
                <NewItem label="Inviter par un lien" testId="signup-link-new">
                  {() => <SignupLinkForm />}
                </NewItem>
              )}
              {state.may.includes('employees.register') && (
                <NewItem label="Inscrire un employé" testId="employee-new">
                  {() => (
                    <EmployeeForm
                      departments={state.departments}
                      onDone={() =>
                        void fetchDirectory()
                          .then((people) => setState({ ...state, people }))
                          .catch(() => undefined)
                      }
                    />
                  )}
                </NewItem>
              )}
            </div>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && (
        <p data-testid="signed-out">
          Vous n'êtes pas connecté. <a href="/api/auth/login">Se connecter</a>
        </p>
      )}
      {state.type === 'error' && (
        <p role="alert">Une erreur est survenue. Réessayez dans un instant.</p>
      )}
      {state.type === 'ready' && <Content people={state.people} departments={state.departments} />}
    </main>
  )
}

function Content({ people, departments }: { people: Person[]; departments: Department[] }) {
  const [search, setSearch] = useState('')
  const shown = people.filter((p) => matches(search, fullName(p)))
  return (
    <>
      <section className="panel">
        <OrgChart people={people} departments={departments} />
      </section>
      <section className="panel">
        <div className="directory-head">
          <h2>Tout le monde</h2>
          <input
            type="search"
            aria-label="Chercher une personne"
            placeholder="Chercher un nom"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        {shown.length === 0 && <p>Personne à ce nom.</p>}
        <ul className="people" data-testid="directory">
          {shown.map((person) => (
            <li key={person.user_id} data-testid="directory-person">
              <Avatar person={person} />
              <span>
                <strong>{fullName(person)}</strong>
                <small>{roles(person, departments)}</small>
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  )
}

function roles(person: Person, departments: Department[]): string {
  const held = person.functions.map((f) => {
    const department = departments.find((d) => d.id === f.department_id)
    return department && department.name !== label(f.function)
      ? `${label(f.function)}, ${department.name}`
      : label(f.function)
  })
  return held.join(' ; ') || 'Sans fonction pour le moment'
}
