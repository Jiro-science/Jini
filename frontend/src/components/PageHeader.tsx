import type { ReactNode } from 'react'

/**
 * En-tête d'une page : le titre, une phrase utile et l'action. L'accueil le pose sur un bandeau à
 * trois grands ronds (`banner`) ; ailleurs, une lumière douce aux mêmes couleurs, sans cadre.
 */
export default function PageHeader({
  title,
  help,
  lead,
  action,
  banner = false,
}: {
  title: string
  help?: ReactNode
  lead?: string
  action?: ReactNode
  banner?: boolean
}) {
  const header = (
    <div className={banner ? 'page-header banner' : 'page-header'}>
      {banner && (
        <svg
          className="shapes"
          viewBox="0 0 1122 115"
          preserveAspectRatio="xMaxYMax slice"
          aria-hidden
        >
          <circle className="shape-sun" cx="860" cy="125" r="105" />
          <circle className="shape-sea" cx="985" cy="20" r="100" />
          <circle className="shape-land" cx="1110" cy="120" r="105" />
        </svg>
      )}
      <div className="page-header-text">
        <h1>
          {title} {help}
        </h1>
        {lead && <p>{lead}</p>}
      </div>
      {action}
    </div>
  )
  if (banner) return header
  return (
    <>
      <Light />
      {header}
    </>
  )
}

export function Light() {
  return (
    <div className="light" aria-hidden>
      <svg viewBox="0 0 1184 330" preserveAspectRatio="none">
        <defs>
          <filter id="light-blur" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="55" />
          </filter>
          <linearGradient id="light-fade" x1="0" x2="0" y1="0" y2="1">
            <stop className="light-page" stopOpacity="0" />
            <stop className="light-page" offset="1" />
          </linearGradient>
        </defs>
        <path className="light-sky" d="M0 0h1184v330H0Z" />
        <g filter="url(#light-blur)">
          <ellipse className="shape-sun" cx="560" cy="0" rx="230" ry="95" />
          <ellipse className="shape-sea" cx="830" cy="10" rx="230" ry="110" />
          <ellipse className="shape-land" cx="1120" cy="10" rx="210" ry="120" />
        </g>
        <path fill="url(#light-fade)" d="M0 0h1184v330H0Z" />
      </svg>
    </div>
  )
}
