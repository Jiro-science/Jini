import { useEffect, useState } from 'react'

type EtatApi = 'verification' | 'operationnelle' | 'indisponible'

const LIBELLES: Record<EtatApi, string> = {
  verification: 'Vérification en cours…',
  operationnelle: 'Opérationnelle',
  indisponible: 'Indisponible',
}

async function lireEtatApi(signal: AbortSignal): Promise<EtatApi> {
  try {
    const reponse = await fetch('/api/health', { signal })
    if (!reponse.ok) return 'indisponible'
    const corps: unknown = await reponse.json()
    const ok =
      typeof corps === 'object' && corps !== null && 'status' in corps && corps.status === 'ok'
    return ok ? 'operationnelle' : 'indisponible'
  } catch {
    return 'indisponible'
  }
}

export default function App() {
  const [etat, setEtat] = useState<EtatApi>('verification')

  useEffect(() => {
    const controleur = new AbortController()
    lireEtatApi(controleur.signal).then((resultat) => {
      if (!controleur.signal.aborted) setEtat(resultat)
    })
    return () => controleur.abort()
  }, [])

  return (
    <main className="page">
      <h1>Jini</h1>
      <p className="sous-titre">Outil interne de gestion de TaxiPay</p>
      <p className={`etat etat-${etat}`} role="status" aria-live="polite">
        API : <strong data-testid="etat-api">{LIBELLES[etat]}</strong>
      </p>
    </main>
  )
}
