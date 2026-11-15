import { useEffect, useState } from 'react'

import {
  fetchAccount,
  NotSignedInError,
  PASSKEY_SETUP_URL,
  refreshPasskeys,
  signOut,
  type Account as AccountData,
} from '../api'
import { Menu } from '../components/Menu'

const DATE_FORMAT = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })

function formatDate(value: string): string {
  return DATE_FORMAT.format(new Date(value))
}

type State =
  | { type: 'loading' }
  | { type: 'signed-in'; account: AccountData }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function Account() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [signingOut, setSigningOut] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    fetchAccount(controller.signal)
      .then((account) => setState({ type: 'signed-in', account }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function handleSignOut() {
    setSigningOut(true)
    try {
      window.location.assign(await signOut())
    } catch {
      setSigningOut(false)
      setState({ type: 'error' })
    }
  }

  return (
    <main className="page">
      <h1>Mon compte</h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && (
        <div data-testid="signed-out">
          <p>Vous n'êtes pas connecté.</p>
          <a className="button" href="/api/auth/login" data-testid="sign-in-link">
            Se connecter
          </a>
        </div>
      )}
      {state.type === 'error' && (
        <p role="alert">Une erreur est survenue. Réessayez dans un instant.</p>
      )}
      {state.type === 'signed-in' && (
        <>
          {state.account.passkey_required && (
            <div className="notice" role="alert" data-testid="passkey-required">
              <p>
                Votre fonction exige une connexion avec votre passkey. Reconnectez-vous en
                l'utilisant pour retrouver vos accès.
              </p>
              <a className="button" href="/api/auth/login" data-testid="passkey-sign-in-link">
                Me reconnecter avec ma passkey
              </a>
            </div>
          )}
          {!state.account.passkey_required && (
            <PasskeySetup
              account={state.account}
              onRefreshed={(account) => setState({ type: 'signed-in', account })}
            />
          )}
          {state.account.bootstrap_review_pending && (
            <div className="notice" role="alert" data-testid="bootstrap-review-pending">
              <p>
                L'initialisation de Jini attend votre réponse : vérifiez qu'elle correspond au
                fichier que vous avez relu, puis confirmez ou contestez.
              </p>
              <a className="button" href="/initialisation" data-testid="bootstrap-review-link">
                Examiner l'initialisation
              </a>
            </div>
          )}
          <Menu permissions={state.account.permissions} />
          <p data-testid="signed-in">Vous êtes connecté.</p>
          <dl className="details">
            <dt>Connecté depuis</dt>
            <dd>{formatDate(state.account.connected_at)}</dd>
            <dt>Fin de la session au plus tard</dt>
            <dd>{formatDate(state.account.session_expires_at)}</dd>
            <dt>Connexion précédente</dt>
            <dd>
              {state.account.previous_login_at
                ? formatDate(state.account.previous_login_at)
                : 'Aucune'}
            </dd>
          </dl>
          <button
            type="button"
            className="button"
            onClick={handleSignOut}
            disabled={signingOut}
            data-testid="sign-out-button"
          >
            Se déconnecter
          </button>
        </>
      )}
    </main>
  )
}

// Ajout d'une passkey (ADR-0014, ADR-0023). Un rôle sensible en exige deux, sur deux appareils :
// ses accès restent en attente d'ici là. Aux autres comptes sans passkey, Jini la recommande.
// L'enregistrement se fait chez Zitadel, dans un nouvel onglet ; la personne revient ensuite
// ici et demande à Jini de relever ses passkeys.
function PasskeySetup({
  account,
  onRefreshed,
}: {
  account: AccountData
  onRefreshed: (account: AccountData) => void
}) {
  const [checking, setChecking] = useState(false)
  const [failed, setFailed] = useState(false)
  const required = account.second_passkey_required
  if (!required && account.passkey_count !== 0) return null

  async function check() {
    setChecking(true)
    setFailed(false)
    try {
      onRefreshed(await refreshPasskeys())
    } catch {
      setFailed(true)
    } finally {
      setChecking(false)
    }
  }

  return (
    <div
      className="notice"
      role={required ? 'alert' : 'status'}
      data-testid={required ? 'second-passkey-required' : 'passkey-recommended'}
    >
      {required ? (
        <p>
          Votre fonction exige deux passkeys, sur deux appareils différents (
          {account.passkey_count ?? '?'} enregistrée pour l'instant). Vos accès s'ouvriront dès la
          seconde. Si vous perdez un appareil, l'autre vous permettra encore de vous connecter.
        </p>
      ) : (
        <p>
          Ajoutez une passkey : vous vous connecterez d'un seul geste (empreinte, visage ou code de
          l'appareil), sans mot de passe ni code à recopier.
        </p>
      )}
      <p>
        Préférez la passkey de votre téléphone : si l'ordinateur affiche un QR code, scannez-le avec
        votre téléphone. N'enregistrez pas de passkey sur un ordinateur partagé.
      </p>
      <a
        className="button"
        href={PASSKEY_SETUP_URL}
        target="_blank"
        rel="noopener noreferrer"
        data-testid="passkey-setup-link"
      >
        Ajouter une passkey
      </a>{' '}
      <button
        type="button"
        className="button"
        onClick={() => void check()}
        disabled={checking}
        data-testid="passkey-refresh"
      >
        C'est fait : vérifier
      </button>
      {failed && (
        <p role="alert" data-testid="passkey-refresh-error">
          Vérification impossible pour l'instant. Réessayez dans un instant.
        </p>
      )}
    </div>
  )
}
