import { useEffect, useState } from 'react'

import DepartureForm from '../components/DepartureForm'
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
import { EmployeeForm, SignupLinkCard } from '../components/PeopleAdmin'

// Fonctions de direction, en tête de l'organigramme, dans cet ordre.
const LEADERSHIP = ['president', 'general_manager', 'finance']

type State =
  | { type: 'loading' }
  | {
      type: 'ready'
      people: Person[]
      departments: Department[]
      offboard: boolean
      invite: boolean
      register: boolean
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
          offboard: account?.permissions.includes('people.offboard') ?? false,
          invite: account?.permissions.includes('shareholders.register') ?? false,
          register: account?.permissions.includes('employees.register') ?? false,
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
      <p>
        <a href="/account">← Mon compte</a>
      </p>
      <h1>
        Annuaire et organigramme <Help section="annuaire" />
      </h1>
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
      {state.type === 'ready' && state.invite && <SignupLinkCard />}
      {state.type === 'ready' && state.register && <EmployeeForm departments={state.departments} />}
      {state.type === 'ready' && state.offboard && <DepartureForm people={state.people} />}
    </main>
  )
}

function Content({ people, departments }: { people: Person[]; departments: Department[] }) {
  const leaders = LEADERSHIP.flatMap((fn) =>
    people
      .filter((p) => p.functions.some((f) => f.function === fn))
      .map((p) => ({ person: p, fn })),
  )
  const active = departments.filter((d) => d.active)
  const membersOf = (departmentId: string) =>
    people.flatMap((p) =>
      p.functions
        .filter((f) => f.department_id === departmentId)
        .map((f) => ({ person: p, fn: f.function })),
    )

  return (
    <>
      <section data-testid="org-chart">
        <h2>Organigramme</h2>
        <h3>Direction</h3>
        {leaders.length === 0 ? (
          <p>Aucune fonction de direction en cours.</p>
        ) : (
          <ul>
            {leaders.map(({ person, fn }) => (
              <li key={`${person.user_id}-${fn}`}>
                {fullName(person)} — {label(fn)}
              </li>
            ))}
          </ul>
        )}
        {active.map((department) => {
          const members = membersOf(department.id).sort(
            (a, b) =>
              Number(b.fn === 'department_head') - Number(a.fn === 'department_head') ||
              fullName(a.person).localeCompare(fullName(b.person), 'fr'),
          )
          return (
            <div key={department.id} data-testid="org-department" data-code={department.code}>
              <h3>{department.name}</h3>
              {members.length === 0 ? (
                <p>Aucun membre.</p>
              ) : (
                <ul>
                  {members.map(({ person, fn }) => (
                    <li key={`${person.user_id}-${fn}`}>
                      {fullName(person)} — {label(fn)}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )
        })}
      </section>
      <section>
        <h2>Annuaire</h2>
        {people.length === 0 ? (
          <p>Personne pour l'instant.</p>
        ) : (
          <table className="table" data-testid="directory">
            <thead>
              <tr>
                <th scope="col">Nom</th>
                <th scope="col">Fonctions</th>
              </tr>
            </thead>
            <tbody>
              {people.map((person) => (
                <tr key={person.user_id} data-testid="directory-person">
                  <td>{fullName(person)}</td>
                  <td>
                    {person.functions
                      .map((f) => {
                        const department = departments.find((d) => d.id === f.department_id)
                        return department
                          ? `${label(f.function)} (${department.name})`
                          : label(f.function)
                      })
                      .join(', ') || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  )
}
