import PageHeader from '../components/PageHeader'

/** Adresse inconnue : lien abîmé ou page qui n'existe plus. */
export default function NotFound() {
  return (
    <main className="page">
      <PageHeader title="Page introuvable" lead="Cette adresse ne mène à aucune page de Jini." />
      <a className="button" href="/" data-testid="not-found">
        Revenir à l'accueil
      </a>
    </main>
  )
}
