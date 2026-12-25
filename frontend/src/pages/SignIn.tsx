import Gate from '../components/Gate'

export default function SignIn() {
  // Le motif exact d'un refus n'est jamais affiché (il reste dans les journaux de Jini).
  const failed = new URLSearchParams(window.location.search).has('error')

  return (
    <Gate title="Bienvenue dans Jini" lead="L’outil de gestion de TaxiPay.">
      <div className="sign-in-brand" aria-label="TaxiPay — Jini">
        <img src="/taxipay-logo.png" alt="TaxiPay" width="164" height="96" />
        <span>Votre espace de gestion</span>
      </div>
      {failed && (
        <p className="notice" role="alert" data-testid="sign-in-failed">
          La connexion n'a pas abouti. Vérifiez vos identifiants ou réessayez. Si le problème
          persiste, contactez l'administrateur technique de Jini.
        </p>
      )}
      <a className="button sign-in-action" href="/api/auth/login" data-testid="sign-in-link">
        Se connecter à Jini
      </a>
      <p className="sign-in-caption">Accès sécurisé à votre espace TaxiPay.</p>
      <details className="new-device" data-testid="new-device">
        <summary>Nouveau téléphone ou ordinateur ?</summary>
        <dl>
          <dt>Sur un ordinateur</dt>
          <dd>
            Choisissez « Se connecter », puis « téléphone ou tablette » quand il demande votre
            passkey, et scannez le QR code avec un téléphone déjà ajouté.
          </dd>
          <dt>Sur un téléphone</dt>
          <dd>
            Sur l'ordinateur qui ouvre déjà Jini : « Mon compte », « Ajouter un appareil », « Un
            téléphone ».
          </dd>
          <dt>Vous avez un mot de passe</dt>
          <dd>Connectez-vous avec lui, puis ajoutez cet appareil dans « Mon compte ».</dd>
          <dt>Plus aucun de vos appareils</dt>
          <dd>Le Président ou un fondateur vous débloque.</dd>
        </dl>
      </details>
    </Gate>
  )
}
