import { useEffect, useState } from 'react'

import {
  fetchAccount,
  NotSignedInError,
  refreshPasskeys,
  signOut,
  type Account as AccountData,
} from '../api'
import AddDevice from '../components/AddDevice'
import Avatar from '../components/Avatar'
import PhotoForm from '../components/PhotoForm'
import PayoutMethod from '../components/PayoutMethod'
import Help from '../components/Help'
import PageHeader from '../components/PageHeader'
import { capacityLabel, functionLabel } from '../labels'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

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
    show(
      () => fetchAccount(controller.signal),
      (account) => setState({ type: 'signed-in', account }),
    ).catch((error: unknown) => {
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
      <PageHeader title="Mon compte" help={<Help section="compte" />} />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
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
          {!state.account.passkey_required && state.account.second_passkey_required && (
            <Devices
              account={state.account}
              onRefreshed={(account) => setState({ type: 'signed-in', account })}
            />
          )}
          {state.account.bootstrap_review_pending && (
            <div className="notice" role="alert" data-testid="bootstrap-review-pending">
              <p>
                L'initialisation de Jini attend votre réponse : vérifiez qu'elle correspond au
                fichier que vous avez relu, puis confirmez ou contestez.
              </p>
              <a className="button" href="/initialisation" data-testid="bootstrap-review-link">
                Examiner l'initialisation
              </a>
            </div>
          )}
          <div className="account" data-testid="signed-in">
            <Profile
              account={state.account}
              onChanged={async () => setState({ type: 'signed-in', account: await fetchAccount() })}
            />
            <section className="panel account-security">
              <h2>Connexion et sécurité</h2>
              <dl className="account-rows">
                <div>
                  <dt>Passkeys (vos appareils)</dt>
                  <dd>{passkeys(state.account.passkey_count)}</dd>
                </div>
                <div>
                  <dt>Connexion en cours</dt>
                  <dd>Depuis le {formatDate(state.account.connected_at)}</dd>
                </div>
                <div>
                  <dt>Connexion précédente</dt>
                  <dd>
                    {state.account.previous_login_at
                      ? formatDate(state.account.previous_login_at)
                      : 'Aucune'}
                  </dd>
                </div>
              </dl>
              {!state.account.passkey_required && !state.account.second_passkey_required && (
                <Devices
                  account={state.account}
                  onRefreshed={(account) => setState({ type: 'signed-in', account })}
                />
              )}
              <p className="discreet">
                Une connexion que vous ne reconnaissez pas ? Prévenez tout de suite l'administrateur
                technique.
              </p>
            </section>
            <div className="account-side">
              {state.account.permissions.includes('payout.own') && <PayoutMethod />}
              {state.account.permissions.includes('files.read_own') && (
                <section className="panel" data-testid="account-files">
                  <h2>Mes fichiers</h2>
                  <p>Les reçus et documents que vous avez joints dans Jini.</p>
                  <a className="button secondary" href="/files">
                    Voir mes fichiers envoyés
                  </a>
                </section>
              )}
            </div>
            <section className="panel account-leave">
              <div>
                <h2>Déconnexion</h2>
                <p>
                  Sans action de votre part, la session se ferme le{' '}
                  {formatDate(state.account.session_expires_at)}.
                </p>
              </div>
              <button
                type="button"
                className="button danger"
                onClick={handleSignOut}
                disabled={signingOut}
                data-testid="sign-out-button"
              >
                Se déconnecter
              </button>
            </section>
          </div>
        </>
      )}
    </main>
  )
}

function passkeys(count: number | null): string {
  if (count === null) return 'Nombre inconnu'
  if (count === 0) return 'Aucune'
  return count === 1 ? '1 enregistrée' : `${count} enregistrées`
}

/** Qui je suis dans Jini : photo, nom, rôles et adresse. */
function Profile({ account, onChanged }: { account: AccountData; onChanged: () => Promise<void> }) {
  const name = [account.given_name, account.family_name].filter(Boolean).join(' ')
  const roles = [
    ...account.functions.map(functionLabel),
    ...account.capacities.map(capacityLabel),
  ].join(', ')
  const avatar = (
    <Avatar
      person={{
        user_id: account.user_id,
        given_name: account.given_name ?? '',
        family_name: account.family_name ?? '',
        photo: account.photo,
        functions: [],
      }}
      tint="green"
    />
  )
  return (
    <section className="panel account-profile">
      {account.permissions.includes('files.upload') ? (
        <PhotoForm present={account.photo !== null} onChanged={onChanged}>
          {avatar}
        </PhotoForm>
      ) : (
        avatar
      )}
      <div className="account-who">
        <h2>{name || 'Votre compte'}</h2>
        {roles && <p>{roles}</p>}
        {account.email && <p className="discreet">{account.email}</p>}
      </div>
    </section>
  )
}

// Mes appareils de confiance (ADR-0065) : une passkey par appareil, ou une passkey que Google ou
// Apple partage entre les siens. Une suffit (ADR-0050) ; Jini recommande la première, puis une
// seconde en secours : sans elle, perdre son appareil impose un déblocage (ADR-0052).
// L'enregistrement se fait chez Zitadel, dans un nouvel onglet ; au retour, Jini relève le nombre.
type Advice = 'required' | 'first' | 'backup'

function adviceFor(account: AccountData): Advice | null {
  if (account.second_passkey_required) return 'required'
  if (account.passkey_count === 0) return 'first'
  if (account.passkey_count === 1) return 'backup'
  return null
}

const ADVICE_TEST_IDS: Record<Advice, string> = {
  required: 'second-passkey-required',
  first: 'passkey-recommended',
  backup: 'backup-passkey-recommended',
}

const ADVICE: Record<Advice, string> = {
  required:
    "Votre fonction exige une passkey, et Jini n'a pas encore pu la compter. Vos accès s'ouvriront dès qu'elle sera relevée.",
  first:
    "Ajoutez votre téléphone : vous vous connecterez d'un seul geste (empreinte, visage ou code), sans mot de passe ni code à recopier.",
  backup:
    'Ajoutez un second appareil, votre téléphone par exemple : vous ouvrirez Jini sur les deux, et la perte du premier ne vous bloquera pas.',
}

function passkeyJustAdded(): boolean {
  return new URLSearchParams(window.location.search).get('passkey') === 'added'
}

function Devices({
  account,
  onRefreshed,
}: {
  account: AccountData
  onRefreshed: (account: AccountData) => void
}) {
  const advice = adviceFor(account)
  const [adding, setAdding] = useState(false)
  // Partie chez Zitadel : à son retour sur cet onglet, Jini relève ses passkeys tout seul.
  const [left, setLeft] = useState(false)
  const [checking, setChecking] = useState(passkeyJustAdded)
  const [failed, setFailed] = useState(false)
  const [added, setAdded] = useState(false)

  const waiting = advice === 'required' || left

  async function refresh() {
    try {
      const refreshed = await refreshPasskeys()
      // Des accès viennent de s'ouvrir : le menu se relit avec eux.
      if (account.second_passkey_required && !refreshed.second_passkey_required)
        return window.location.reload()
      if ((refreshed.passkey_count ?? 0) > (account.passkey_count ?? 0)) {
        setAdded(true)
        setLeft(false)
        setAdding(false)
      }
      onRefreshed(refreshed)
    } catch {
      setFailed(true)
    } finally {
      setChecking(false)
    }
  }

  function check() {
    setChecking(true)
    setFailed(false)
    void refresh()
  }

  // « Continuer » chez Zitadel mène à /account?passkey=added.
  useEffect(() => {
    if (!passkeyJustAdded()) return
    window.history.replaceState(window.history.state, '', window.location.pathname)
    void refresh()
    // Une seule fois, à l'arrivée.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!waiting) return
    const back = () => {
      if (document.visibilityState === 'visible') check()
    }
    document.addEventListener('visibilitychange', back)
    return () => document.removeEventListener('visibilitychange', back)
    // `check` change à chaque rendu ; seule l'attente compte ici.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waiting])

  return (
    <div
      className={advice ? 'notice' : undefined}
      role={advice === 'required' ? 'alert' : undefined}
      data-testid={advice ? ADVICE_TEST_IDS[advice] : undefined}
    >
      {added && (
        <p role="status" data-testid="device-added">
          Appareil ajouté. Vous pouvez maintenant l'utiliser pour ouvrir Jini.
        </p>
      )}
      {advice && <p>{ADVICE[advice]}</p>}
      <button
        type="button"
        className={advice ? 'button' : 'button secondary'}
        onClick={() => setAdding(true)}
        data-testid="add-device-button"
      >
        Ajouter un appareil
      </button>{' '}
      {waiting && (
        <button
          type="button"
          className="button secondary"
          onClick={check}
          disabled={checking}
          data-testid="passkey-refresh"
        >
          C'est fait : vérifier
        </button>
      )}
      {failed && (
        <p role="alert" data-testid="passkey-refresh-error">
          Vérification impossible pour l'instant. Réessayez dans un instant.
        </p>
      )}
      {adding && <AddDevice onLeave={() => setLeft(true)} onClose={() => setAdding(false)} />}
    </div>
  )
}
