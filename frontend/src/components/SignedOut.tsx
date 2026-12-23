/** Hors session (ou session finie) : le dire, et de quoi se connecter. */
export default function SignedOut() {
  return (
    <div data-testid="signed-out">
      <p>Vous n'êtes pas connecté.</p>
      <a className="button" href="/api/auth/login" data-testid="sign-in-link">
        Se connecter
      </a>
    </div>
  )
}
