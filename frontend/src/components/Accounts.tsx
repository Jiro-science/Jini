import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  CHANGE_EVENT,
  fetchAccounts,
  moveEmployee,
  resendInvitation,
  type AccountsView,
  type TechnicalAccount,
} from '../api'
import { formatDay, of } from '../format'
import { show } from '../memory'
import { FormFoot } from './Fields'
import FilteredList from './FilteredList'
import NewItem from './NewItem'
import { RecordRow, RecordSheet } from './Records'
import Waiting from './Waiting'

// L'état technique des comptes, pour l'administrateur technique (ADR-0062) : de quoi aider
// quelqu'un à entrer dans Jini, sans rien voir de son travail.

function failureOf(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.status === 429) return 'Beaucoup de demandes : réessayez dans quelques minutes.'
    if (error.reason) return error.reason
  }
  return "Ce n'est pas passé. Réessayez dans un instant."
}

function stateOf(account: TechnicalAccount): { label: string; tone?: string } {
  if (account.invitation_pending) return { label: 'Invitation en attente', tone: 'attente' }
  if (account.status === 'active') return { label: 'Actif', tone: 'ok' }
  return { label: account.status === 'pending' ? 'En attente' : 'Fermé' }
}

const lastSeen = (account: TechnicalAccount) =>
  account.last_login_at
    ? `Dernière connexion le ${formatDay(account.last_login_at)}`
    : 'Jamais connecté'

function passkeys(count: number | null): string {
  if (count === null) return 'Inconnu avant la première connexion'
  return count === 0 ? 'Aucune' : String(count)
}

export default function Accounts() {
  const [view, setView] = useState<AccountsView | null>(null)
  const [failed, setFailed] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [sent, setSent] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    const read = () =>
      show(() => fetchAccounts(controller.signal), setView).catch(() => {
        if (!controller.signal.aborted) setFailed(true)
      })
    void read()
    // Un employé inscrit juste au-dessus paraît aussitôt.
    window.addEventListener(CHANGE_EVENT, read)
    return () => {
      controller.abort()
      window.removeEventListener(CHANGE_EVENT, read)
    }
  }, [])

  async function act(action: () => Promise<void>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      return true
    } catch (error) {
      setFailure(failureOf(error))
      return false
    }
  }

  const chosen = view?.accounts.find((a) => a.user_id === open)
  return (
    <section className="panel" data-testid="accounts">
      <h2>Comptes</h2>
      {failed && !view && <p role="alert">Les comptes ne se chargent pas. Réessayez.</p>}
      {!failed && !view && <Waiting />}
      {view && (
        <FilteredList
          rows={view.accounts}
          text={(account) => account.name}
          placeholder="Chercher un compte"
          all="Tous"
          kinds={[
            {
              key: 'invited',
              label: 'Invitation en attente',
              keeps: (account) => account.invitation_pending,
            },
          ]}
          label="Filtrer les comptes"
          testId="accounts-filters"
        >
          {(account) => (
            <RecordRow
              key={account.user_id}
              testId="account-line"
              title={account.name}
              note={lastSeen(account)}
              status={stateOf(account)}
              onOpen={() => {
                setFailure(null)
                setSent(false)
                setOpen(account.user_id)
              }}
            />
          )}
        </FilteredList>
      )}
      {view && chosen && (
        <RecordSheet
          testId="account-sheet"
          title={chosen.name}
          status={stateOf(chosen)}
          facts={[
            ['Connexion', lastSeen(chosen)],
            ['Passkeys', passkeys(chosen.passkey_count)],
            ['Pôle', view.departments.find((d) => d.id === chosen.movable_from)?.name],
          ]}
          failure={failure}
          onClose={() => setOpen(null)}
          actions={
            (chosen.invitation_pending || chosen.movable_from) && (
              <>
                {chosen.movable_from && (
                  <NewItem
                    label="Changer de pôle"
                    testId="account-move"
                    failure={failure}
                    secondary
                  >
                    {(closing) => (
                      <MoveForm
                        account={chosen}
                        departments={view.departments}
                        onMove={closing((department: string) =>
                          act(() => moveEmployee(chosen.user_id, department)),
                        )}
                      />
                    )}
                  </NewItem>
                )}
                {chosen.invitation_pending && (
                  <button
                    type="button"
                    className="button"
                    disabled={sent}
                    onClick={() =>
                      void act(() => resendInvitation(chosen.user_id)).then((ok) => setSent(ok))
                    }
                    data-testid="account-invite"
                  >
                    {sent ? 'Invitation envoyée' : "Renvoyer l'invitation"}
                  </button>
                )}
              </>
            )
          }
        />
      )}
    </section>
  )
}

function MoveForm({
  account,
  departments,
  onMove,
}: {
  account: TechnicalAccount
  departments: AccountsView['departments']
  onMove: (department: string) => Promise<boolean>
}) {
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const department = String(new FormData(event.currentTarget).get('department') ?? '')
    setBusy(true)
    if (!(await onMove(department))) setBusy(false)
  }

  return (
    <form className="form" onSubmit={(event) => void submit(event)} data-testid="move-form">
      <h2>Changer de pôle</h2>
      <label>
        Nouveau pôle {of(account.name)}
        <select name="department" required defaultValue="">
          <option value="" disabled>
            Choisir…
          </option>
          {departments
            .filter((d) => d.id !== account.movable_from)
            .map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
        </select>
      </label>
      <FormFoot
        outcome="Le Président et les fondateurs seront prévenus."
        submit="Changer de pôle"
        busy={busy}
      />
    </form>
  )
}
