import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  createDepartment,
  fetchDepartments,
  NotSignedInError,
  updateDepartment,
  type Department,
} from '../api'
import Dialog from '../components/Dialog'
import NewItem from '../components/NewItem'
import PageHeader from '../components/PageHeader'
import { Row } from '../components/Records'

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

export default function Departments({ canManage }: { canManage: boolean }) {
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
        lead="Les équipes de l'entreprise."
        action={
          state.type === 'ready' &&
          canManage && (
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
          <div className="panel">
            <ul className="records" data-testid="departments">
              {state.departments.map((department) => (
                <DepartmentRow
                  key={department.id}
                  department={department}
                  failure={failure}
                  canManage={canManage}
                  onChange={(change, why) =>
                    run(() => updateDepartment(department.id, change, why))
                  }
                />
              ))}
            </ul>
          </div>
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
  failure,
  canManage,
  onChange,
}: {
  department: Department
  failure: string | null
  canManage: boolean
  onChange: (change: { name?: string; active?: boolean }, why: string) => Promise<boolean>
}) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState(department.name)
  const [why, setWhy] = useState('')
  const done = (ok: boolean) => {
    if (!ok) return
    setWhy('')
    setOpen(false)
  }

  return (
    <li data-testid="department" data-code={department.code} data-active={department.active}>
      <Row editable={canManage} onOpen={() => setOpen(true)} testId="department-edit">
        <span className="record-main">
          <strong>{department.name}</strong>
        </span>
        <span className={department.active ? 'pill ok' : 'pill'}>
          {department.active ? 'Actif' : 'Désactivé'}
        </span>
      </Row>
      {open && (
        <Dialog label={department.name} onClose={() => setOpen(false)}>
          {failure && (
            <p role="alert" className="notice">
              {failure}
            </p>
          )}
          <form
            className="form"
            onSubmit={(event) => {
              event.preventDefault()
              void onChange({ name }, why).then(done)
            }}
          >
            <h2>{department.name}</h2>
            <label>
              Nom du pôle
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                minLength={2}
                maxLength={80}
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
              />
            </label>
            <div className="actions">
              <button
                type="button"
                className="button secondary"
                disabled={why.trim().length < 3}
                onClick={() => void onChange({ active: !department.active }, why).then(done)}
                data-testid="department-toggle"
              >
                {department.active ? 'Désactiver' : 'Réactiver'}
              </button>
              <button type="submit" className="button" disabled={name.trim() === department.name}>
                Renommer
              </button>
            </div>
          </form>
        </Dialog>
      )}
    </li>
  )
}
