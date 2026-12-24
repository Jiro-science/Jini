/** La forme de la page en gris, le temps d'une première lecture. */
export default function Waiting({ title = false }: { title?: boolean }) {
  return (
    <div className="waiting" role="status" aria-label="Chargement">
      {title && <span className="waiting-title" />}
      <span />
      <span />
      <span />
      <span />
    </div>
  )
}
