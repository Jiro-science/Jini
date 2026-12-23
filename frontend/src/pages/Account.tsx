import { useEffect, useState } from 'react'

import {
  fetchAccount,
  NotSignedInError,
  PASSKEY_SETUP_URL,
  refreshPasskeys,
  signOut,
  type Account as AccountData,
} from '../api'
import Avatar from '../components/Avatar'
import PhotoForm from '../components/PhotoForm'
import PayoutMethod from '../components/PayoutMethod'
import Help from '../components/Help'
import PageHeader from '../components/PageHeader'
import { capacityLabel, functionLabel } from '../labels'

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
      <PageHeader title="Mon compte" help={<Help section="compte" />} />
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
          {!state.account.passkey_required && state.account.second_passkey_required && (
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
          <div className="account" data-testid="signed-in">
            <Profile
              account={state.account}
              onChanged={async () => setState({ type: 'signed-in', account: await fetchAccount() })}
            />
            <section className="panel account-security">
              <h2>Connexion et sécurité</h2>
              <dl className="account-rows">
                <div>
                  <dt>Passkeys</dt>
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
                <PasskeySetup
                  account={state.account}
                  onRefreshed={(account) => setState({ type: 'signed-in', account })}
                />
              )}
              <p className="discreet">
                Une connexion que vous ne reconnaissez pas ? Prévenez tout de suite l'administrateur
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
                <h2>Quitter Jini</h2>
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

// Ajout d'une passkey (ADR-0014, ADR-0023). Un rôle sensible en exige deux, sur deux appareils :
// ses accès restent en attente d'ici là. Aux autres comptes, Jini recommande une passkey, puis
// une seconde en secours : sans elle, perdre son appareil impose un déblocage confirmé par deux
// personnes (codes de secours reportés, #75). L'enregistrement se fait chez Zitadel, dans un
// nouvel onglet ; la personne revient ensuite ici et demande à Jini de relever ses passkeys.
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

function passkeyJustAdded(): boolean {
  return new URLSearchParams(window.location.search).get('passkey') === 'added'
}

function PasskeySetup({
  account,
  onRefreshed,
}: {
  account: AccountData
  onRefreshed: (account: AccountData) => void
}) {
  const advice = adviceFor(account)
  // Retour de Zitadel après l'ajout : la vérification part d'emblée, sans état changé dans l'effet.
  const [checking, setChecking] = useState(() => advice !== null && passkeyJustAdded())
  const [failed, setFailed] = useState(false)

  function check() {
    setChecking(true)
    setFailed(false)
    void refresh()
  }

  async function refresh() {
    try {
      const refreshed = await refreshPasskeys()
      // Des accès viennent de s'ouvrir : le menu se relit avec eux.
      if (account.second_passkey_required && !refreshed.second_passkey_required)
        window.location.reload()
      else onRefreshed(refreshed)
    } catch {
      setFailed(true)
    } finally {
      setChecking(false)
    }
  }

  // Retour depuis Zitadel après l'ajout (« Continuer » mène à /account?passkey=added), ou
  // retour sur cet onglet après l'avoir fait dans un autre : Jini relève les passkeys tout seul.
  const waiting = advice !== null
  useEffect(() => {
    if (!waiting) return
    if (passkeyJustAdded()) {
      window.history.replaceState(null, '', window.location.pathname)
      void refresh()
    }
    const back = () => {
      if (document.visibilityState === 'visible') void check()
    }
    document.addEventListener('visibilitychange', back)
    return () => document.removeEventListener('visibilitychange', back)
    // `check` change à chaque rendu ; seul le besoin d'une passkey compte ici.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waiting])

  if (advice === null) return null

  return (
    <div
      className="notice"
      role={advice === 'required' ? 'alert' : 'status'}
      data-testid={ADVICE_TEST_IDS[advice]}
    >
      {advice === 'required' && (
        <p>
          Votre fonction exige une passkey. Jini n'a pas encore pu la compter : vos accès
          s'ouvriront dès qu'elle sera relevée. Après l'avoir ajoutée, choisissez « C'est fait :
          vérifier ».
        </p>
      )}
      {advice === 'first' && (
        <p>
          Ajoutez une passkey : vous vous connecterez d'un seul geste (empreinte, visage ou code de
          l'appareil), sans mot de passe ni code à recopier.
        </p>
      )}
      {advice === 'backup' && (
        <p>
          Vous pouvez ajouter une passkey sur un autre appareil : si vous perdez le premier, vous
          pourrez encore vous connecter.
        </p>
      )}
      <p>
        {advice === 'first' &&
          "Préférez la passkey de votre téléphone : si l'ordinateur affiche un QR code, scannez-le avec votre téléphone. "}
        N'enregistrez pas de passkey sur un ordinateur partagé.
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
        className="button secondary"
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
