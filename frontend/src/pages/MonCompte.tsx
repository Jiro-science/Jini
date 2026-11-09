import { useEffect, useState } from 'react'

import { lireMonCompte, NonConnecte, seDeconnecter, type MonCompte as Compte } from '../api'

const FORMAT = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })

function date(valeur: string): string {
  return FORMAT.format(new Date(valeur))
}

type Etat =
  | { type: 'chargement' }
  | { type: 'connecte'; compte: Compte }
  | { type: 'non-connecte' }
  | { type: 'erreur' }

export default function MonCompte() {
  const [etat, setEtat] = useState<Etat>({ type: 'chargement' })
  const [sortie, setSortie] = useState(false)

  useEffect(() => {
    const controleur = new AbortController()
    lireMonCompte(controleur.signal)
      .then((compte) => setEtat({ type: 'connecte', compte }))
      .catch((erreur: unknown) => {
        if (controleur.signal.aborted) return
        setEtat(erreur instanceof NonConnecte ? { type: 'non-connecte' } : { type: 'erreur' })
      })
    return () => controleur.abort()
  }, [])

  async function deconnecter() {
    setSortie(true)
    try {
      window.location.assign(await seDeconnecter())
    } catch {
      setSortie(false)
      setEtat({ type: 'erreur' })
    }
  }

  return (
    <main className="page">
      <h1>Mon compte</h1>
      {etat.type === 'chargement' && <p role="status">Chargement…</p>}
      {etat.type === 'non-connecte' && (
        <>
          <p>Vous n'êtes pas connecté.</p>
          <a className="bouton" href="/api/auth/login">
            Se connecter
          </a>
        </>
      )}
      {etat.type === 'erreur' && (
        <p role="alert">Une erreur est survenue. Réessayez dans un instant.</p>
      )}
      {etat.type === 'connecte' && (
        <>
          <p data-testid="statut-connexion">Vous êtes connecté.</p>
          <dl className="details">
            <dt>Connecté depuis</dt>
            <dd>{date(etat.compte.connected_at)}</dd>
            <dt>Fin de la session au plus tard</dt>
            <dd>{date(etat.compte.session_expires_at)}</dd>
            <dt>Connexion précédente</dt>
            <dd>
              {etat.compte.previous_login_at ? date(etat.compte.previous_login_at) : 'Aucune'}
            </dd>
          </dl>
          <button type="button" className="bouton" onClick={deconnecter} disabled={sortie}>
            Se déconnecter
          </button>
        </>
      )}
    </main>
  )
}
