import Icon from '../components/Icon'

// Connexion (porteur, 18/11/2026 : « même la page de login, conçois-la bien ») : un panneau de
// marque TaxiPay et la carte de connexion. La connexion elle-même se fait chez Zitadel (passkey,
// ou mot de passe et code pour les comptes de test locaux).
const PROMISES = [
  { icon: 'shield', title: 'Vérifiable', text: 'Chaque opération est tracée et chaînée.' },
  { icon: 'pie', title: 'Transparent', text: 'Capital, dépenses et patrimoine, au clair.' },
  { icon: 'check', title: 'Simple', text: 'Sur téléphone comme sur ordinateur.' },
]

export default function SignIn() {
  // Le motif exact d'un refus n'est jamais affiché (il reste dans les journaux de Jini).
  const failed = new URLSearchParams(window.location.search).has('error')

  return (
    <main className="login">
      <section className="login-brand" aria-hidden="true">
        <div className="login-brand-inner">
          <p className="login-kicker">TaxiPay · Libreville</p>
          <p className="login-title">Jini</p>
          <p className="login-lead">L’outil interne de gestion de TaxiPay.</p>
          <ul className="login-promises">
            {PROMISES.map((p) => (
              <li key={p.title}>
                <span className="login-promise-icon">
                  <Icon name={p.icon} size={18} />
                </span>
                <span>
                  <strong>{p.title}</strong>
                  <small>{p.text}</small>
                </span>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <section className="login-panel">
        <div className="login-card">
          <img src="/taxipay-logo.png" alt="TaxiPay" className="login-logo" />
          <h1>Connexion</h1>
          <p className="subtitle">Accédez à votre espace Jini.</p>
          {failed && (
            <p role="alert" className="notice" data-testid="sign-in-failed">
              La connexion n'a pas abouti. Si le problème persiste, contactez l'administrateur
              technique de Jini.
            </p>
          )}
          <a className="button login-button" href="/api/auth/login" data-testid="sign-in-link">
            Se connecter
          </a>
          <p className="login-help">
            <Icon name="shield" size={16} />
            Connexion sécurisée par passkey (empreinte, visage ou code de l’appareil).
          </p>
        </div>
        <p className="login-foot">© TaxiPay SAS · Usage interne</p>
      </section>
    </main>
  )
}
