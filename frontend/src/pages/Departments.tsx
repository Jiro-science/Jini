import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  createDepartment,
  fetchDepartments,
  NotSignedInError,
  updateDepartment,
  type Department,
} from '../api'
import NewItem from '../components/NewItem'
import PageHeader from '../components/PageHeader'

// Messages affichés selon le code stable renvoyé par l'API.
const ERRORS: Record<string, string> = {
  department_name_taken: 'Un pôle actif porte déjà ce nom.',
  department_in_use:
    'Des personnes ont une fonction en cours dans ce pôle : désactivation impossible.',
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    const known = error.code ? ERRORS[error.code] : undefined
    if (known) return known
    if (error.status === 403) return 'Seul le Président gère les pôles.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; departments: Department[] }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function Departments() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  async function reload() {
    try {
      setState({ type: 'ready', departments: await fetchDepartments() })
    } catch (error) {
      setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    fetchDepartments(controller.signal)
      .then((departments) => setState({ type: 'ready', departments }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>) {
    setFailure(null)
    try {
      await action()
      await reload()
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Pôles"
        action={
          state.type === 'ready' && (
            <NewItem label="Nouveau pôle" testId="department-new" failure={failure}>
              {(closing) => (
                <CreateForm
                  onCreate={closing((name: string, why: string) =>
                    run(() => createDepartment(name, why)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="department-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <ul className="list" data-testid="departments">
            {state.departments.map((department) => (
              <DepartmentRow
                key={department.id}
                department={department}
                onChange={(change, why) => run(() => updateDepartment(department.id, change, why))}
              />
            ))}
          </ul>
        </>
      )}
    </main>
  )
}

function CreateForm({ onCreate }: { onCreate: (name: string, why: string) => Promise<boolean> }) {
  const [name, setName] = useState('')
  const [why, setWhy] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (await onCreate(name, why)) {
      setName('')
      setWhy('')
    }
  }

  return (
    <form className="form" onSubmit={submit} data-testid="department-create">
      <h2>Nouveau pôle</h2>
      <label>
        Nom
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          minLength={2}
          maxLength={80}
          name="name"
        />
      </label>
      <label>
        Pourquoi
        <input
          value={why}
          onChange={(e) => setWhy(e.target.value)}
          required
          minLength={3}
          maxLength={500}
          name="rationale"
        />
      </label>
      <small>
        Pas de donnée personnelle dans le « pourquoi » : il est conservé dans le journal d'audit.
      </small>
      <button type="submit" className="button">
        Créer
      </button>
    </form>
  )
}

function DepartmentRow({
  department,
  onChange,
}: {
  department: Department
  onChange: (change: { name?: string; active?: boolean }, why: string) => Promise<boolean>
}) {
  const [name, setName] = useState(department.name)
  const [why, setWhy] = useState('')

  return (
    <li data-testid="department" data-code={department.code} data-active={department.active}>
      <input
        aria-label="Nom du pôle"
        value={name}
        onChange={(e) => setName(e.target.value)}
        maxLength={80}
      />
      <input
        aria-label="Pourquoi"
        placeholder="Pourquoi"
        value={why}
        onChange={(e) => setWhy(e.target.value)}
        maxLength={500}
      />
      <button
        type="button"
        className="button"
        disabled={why.trim().length < 3 || name.trim() === department.name}
        onClick={() => void onChange({ name }, why).then((ok) => ok && setWhy(''))}
      >
        Renommer
      </button>
      <button
        type="button"
        className="button"
        disabled={why.trim().length < 3}
        onClick={() =>
          void onChange({ active: !department.active }, why).then((ok) => ok && setWhy(''))
        }
        data-testid="department-toggle"
      >
        {department.active ? 'Désactiver' : 'Réactiver'}
      </button>
      {!department.active && <span> (désactivé)</span>}
    </li>
  )
}
