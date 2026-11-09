export default function SignIn() {
  // Le motif exact d'un refus n'est jamais affiché (il reste dans les journaux de Jini).
  const failed = new URLSearchParams(window.location.search).has('error')

  return (
    <main className="page">
      <h1>Connexion</h1>
      {failed && (
        <p role="alert" data-testid="sign-in-failed">
          La connexion n'a pas abouti. Si le problème persiste, contactez l'administrateur technique
          de Jini.
        </p>
      )}
      <a className="button" href="/api/auth/login" data-testid="sign-in-link">
        Se connecter
      </a>
    </main>
  )
}
