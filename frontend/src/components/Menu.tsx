import { visibleEntries } from '../menu'

export function Menu({ permissions }: { permissions: readonly string[] }) {
  return (
    <nav className="menu" aria-label="Menu principal">
      {visibleEntries(permissions).map((entry) => (
        <a key={entry.path} href={entry.path} data-testid={entry.testId}>
          {entry.label}
        </a>
      ))}
    </nav>
  )
}
