// Aide contextuelle (SPEC §4.9) : le « ? » ouvre la section du guide de la page.
export default function Help({ section }: { section: string }) {
  return (
    <a
      className="help"
      href={`/guide#${section}`}
      aria-label="Aide sur cette page"
      data-testid="help"
    >
      ?
    </a>
  )
}
