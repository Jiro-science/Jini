import type { ReactNode } from 'react'

import { Light } from './PageHeader'

/** Page d'entrée sans session (connexion, inscription, signature, vérification) : une carte. */
export default function Gate({
  title,
  lead,
  wide = false,
  children,
}: {
  title: string
  lead?: ReactNode
  wide?: boolean
  children: ReactNode
}) {
  return (
    <main className={wide ? 'gate wide' : 'gate'}>
      <Light />
      <div className="gate-card">
        <h1>{title}</h1>
        {lead && <p className="lead">{lead}</p>}
        {children}
      </div>
    </main>
  )
}
