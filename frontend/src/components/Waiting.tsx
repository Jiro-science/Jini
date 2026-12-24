/** La forme de la page en gris, le temps d'une première lecture. */
export default function Waiting({ title = false }: { title?: boolean }) {
  return (
    <div className="page-skeleton" role="status" aria-label="Chargement">
      {title && <span className="page-skeleton-title" />}
      <span />
      <span />
      <span />
      <span />
    </div>
  )
}
