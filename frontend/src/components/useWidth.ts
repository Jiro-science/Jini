import { useLayoutEffect, useRef, useState } from 'react'

/** Largeur réelle du cadre : un graphique dessiné à cette taille garde des textes lisibles sur
 * téléphone comme sur grand écran, au lieu d'être agrandi ou réduit comme une image. */
export function useWidth<T extends HTMLElement>(initial: number) {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(initial)
  // Mesurée avant le premier affichage : le graphique n'élargit jamais la page, même un instant.
  useLayoutEffect(() => {
    const element = ref.current
    if (!element) return
    const style = getComputedStyle(element)
    const inner =
      element.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
    if (inner > 0) setWidth(Math.round(inner))
    const observer = new ResizeObserver(([entry]) => {
      if (entry && entry.contentRect.width > 0) setWidth(Math.round(entry.contentRect.width))
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return { ref, width }
}
