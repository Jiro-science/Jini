import Gate from '../components/Gate'

export default function SignIn() {
  // Le motif exact d'un refus n'est jamais affiché (il reste dans les journaux de Jini).
  const failed = new URLSearchParams(window.location.search).has('error')

  return (
    <Gate title="Bienvenue dans Jini" lead="L'outil de gestion de TaxiPay.">
      {failed && (
        <p role="alert" data-testid="sign-in-failed">
          La connexion n'a pas abouti. Si le problème persiste, contactez l'administrateur technique
          de Jini.
        </p>
      )}
      <a className="button" href="/api/auth/login" data-testid="sign-in-link">
        Se connecter
      </a>
    </Gate>
  )
}
