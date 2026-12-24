// Le clavier d'un téléphone couvre le bas de la page sans la réduire. La fenêtre prend alors la
// place qui reste : le champ où l'on écrit et le bouton du bas sont toujours au-dessus de lui.

/** Moins que ce clavier-là, c'est la barre d'adresse qui bouge. */
const SMALLEST = 120

export function followKeyboard(dialog: HTMLDialogElement): () => void {
  const view = window.visualViewport
  if (!view) return () => undefined
  const place = () => {
    // Une page agrandie avec deux doigts réduit aussi cette place, sans clavier.
    const covered = view.scale > 1.01 ? 0 : window.innerHeight - view.height
    const open = covered > SMALLEST
    if (open) {
      dialog.style.setProperty('--visible-top', `${view.offsetTop}px`)
      dialog.style.setProperty('--visible-height', `${view.height}px`)
    }
    if (open === (dialog.dataset.keyboard !== undefined)) return
    if (open) dialog.dataset.keyboard = ''
    else delete dialog.dataset.keyboard
    const field = document.activeElement
    if (open && field && dialog.contains(field)) field.scrollIntoView({ block: 'center' })
  }
  // Passer d'un champ à l'autre, clavier ouvert : le nouveau se montre aussi.
  const reveal = (event: FocusEvent) => {
    if (dialog.dataset.keyboard !== undefined)
      (event.target as Element).scrollIntoView({ block: 'center' })
  }
  place()
  view.addEventListener('resize', place)
  view.addEventListener('scroll', place)
  dialog.addEventListener('focusin', reveal)
  return () => {
    view.removeEventListener('resize', place)
    view.removeEventListener('scroll', place)
    dialog.removeEventListener('focusin', reveal)
  }
}
