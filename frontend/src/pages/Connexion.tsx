export default function Connexion() {
  // Le motif exact d'un refus n'est jamais affiché (il reste dans les journaux de Jini).
  const echec = new URLSearchParams(window.location.search).has('erreur')

  return (
    <main className="page">
      <h1>Connexion</h1>
      {echec && (
        <p role="alert">
          La connexion n'a pas abouti. Si le problème persiste, contactez l'administrateur technique
          de Jini.
        </p>
      )}
      <a className="bouton" href="/api/auth/login">
        Se connecter
      </a>
    </main>
  )
}
