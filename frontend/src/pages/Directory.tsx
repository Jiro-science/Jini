import { useEffect, useState } from 'react'

import Accounts from '../components/Accounts'
import Avatar from '../components/Avatar'
import DepartureForm from '../components/DepartureForm'
import FilteredList from '../components/FilteredList'
import KeptTeams from '../components/KeptTeams'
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
import PageHeader from '../components/PageHeader'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

type State =
  | { type: 'loading' }
  | {
      type: 'ready'
      people: Person[]
      departments: Department[]
      may: readonly string[]
      me: string
    }
  | { type: 'signed-out' }
  | { type: 'error' }

function fullName(person: Person): string {
  return `${person.given_name} ${person.family_name}`
}

export default function Directory() {
  const [state, setState] = useState<State>({ type: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    show(
      () =>
        Promise.all([
          fetchDirectory(controller.signal),
          fetchDepartments(controller.signal),
          fetchAccount(controller.signal).catch(() => null),
        ]),
      ([people, departments, account]) =>
        setState({
          type: 'ready',
          people,
          departments,
          may: account?.permissions ?? [],
          me: account?.user_id ?? '',
        }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
    })
    return () => controller.abort()
  }, [])

  async function refresh() {
    const people = await fetchDirectory().catch(() => null)
    if (people) setState((now) => (now.type === 'ready' ? { ...now, people } : now))
  }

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
                  {() => <DepartureForm people={state.people} onDone={() => void refresh()} />}
                </NewItem>
              )}
              {state.may.includes('shareholders.register') && (
                <NewItem label="Inviter par un lien" testId="signup-link-new" secondary>
                  {() => <SignupLinkForm />}
                </NewItem>
              )}
              {state.may.includes('employees.register') && (
                <NewItem label="Inscrire un employé" testId="employee-new">
                  {() => (
                    <EmployeeForm departments={state.departments} onDone={() => void refresh()} />
                  )}
                </NewItem>
              )}
            </div>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'error' && (
        <p role="alert">Une erreur est survenue. Réessayez dans un instant.</p>
      )}
      {state.type === 'ready' && <Content people={state.people} departments={state.departments} />}
      {state.type === 'ready' && state.may.includes('accounts.support') && <Accounts />}
      {state.type === 'ready' && state.may.includes('messaging.teams_administer') && (
        <KeptTeams me={state.me} />
      )}
    </main>
  )
}

function Content({ people, departments }: { people: Person[]; departments: Department[] }) {
  const inside = (person: Person, id: string) =>
    person.functions.some((f) => f.department_id === id)
  const active = departments
    .filter((d) => d.active)
    .toSorted((a, b) => a.name.localeCompare(b.name, 'fr'))
  return (
    <>
      <section className="panel">
        <OrgChart people={people} departments={departments} />
      </section>
      <section className="panel">
        <h2>Tout le monde</h2>
        <FilteredList
          rows={people.toSorted((a, b) => fullName(a).localeCompare(fullName(b), 'fr'))}
          text={(person) => `${fullName(person)} ${roles(person, departments)}`}
          placeholder="Chercher un nom"
          all="Tous"
          kinds={[
            ...active.map((d) => ({
              key: d.id,
              label: d.name,
              keeps: (person: Person) => inside(person, d.id),
            })),
            {
              key: 'none',
              label: 'Sans pôle',
              keeps: (person) => !active.some((d) => inside(person, d.id)),
            },
          ]}
          others="autres pôles"
          label="Filtrer par pôle"
          testId="directory-filters"
          listTestId="directory"
          className="people"
        >
          {(person) => (
            <li key={person.user_id} data-testid="directory-person">
              <Avatar person={person} tint={tintOf(person)} />
              <span>
                <strong>{fullName(person)}</strong>
                <small>{roles(person, departments)}</small>
              </span>
            </li>
          )}
        </FilteredList>
      </section>
    </>
  )
}

/** Mêmes teintes que l'organigramme : Président, directeur général, responsable de pôle. */
function tintOf(person: Person) {
  const holds = (fn: string) => person.functions.some((f) => f.function === fn)
  if (holds('president')) return 'yellow'
  if (holds('general_manager')) return 'blue'
  return holds('department_head') ? 'green' : 'neutral'
}

function roles(person: Person, departments: Department[]): string {
  const held = person.functions.map((f) => {
    const department = departments.find((d) => d.id === f.department_id)
    return department && department.name !== label(f.function)
      ? `${label(f.function)}, ${department.name}`
      : label(f.function)
  })
  return held.join(' ; ') || 'Sans fonction pour le moment'
}
