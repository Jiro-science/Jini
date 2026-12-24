import { useEffect, useRef, useState, startTransition } from 'react'

// Passer d'une page à l'autre sans recharger Jini : le menu, la messagerie et ce qui est déjà lu
// restent en place. Un lien ordinaire (`<a href>`) suffit, aucun composant spécial.

export type Address = {
  path: string
  search: string
  /** Change à chaque visite : la même page, demandée de nouveau, repart de zéro. */
  turn: number
}

const GO = 'jini:go'

/** Au-delà, la prochaine page se recharge vraiment : Jini a pu être mis à jour entre-temps. */
const STALE = 60 * 60_000
const started = Date.now()

/** Hors de l'application, ou fenêtres sans menu : le navigateur s'en charge. */
const OUTSIDE = /^\/(api|sign-in|reconnexion|signer|inscription|messagerie\/fenetre)(\/|$)/

const inside = (url: URL) =>
  url.origin === location.origin &&
  !OUTSIDE.test(url.pathname) &&
  !OUTSIDE.test(location.pathname) &&
  !/\.[a-z0-9]+$/i.test(url.pathname) &&
  Date.now() - started < STALE

/** Ouvre une page de Jini. */
export function go(href: string): void {
  const url = new URL(href, location.href)
  if (!inside(url)) return location.assign(href)
  history.pushState(null, '', url)
  dispatchEvent(new Event(GO))
}

function follow(event: MouseEvent) {
  if (event.defaultPrevented || event.button !== 0) return
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  const link = (event.target as Element).closest?.('a')
  if (!link || !link.href || link.hasAttribute('download')) return
  if (link.target && link.target !== '_self') return
  const url = new URL(link.href)
  // Une ancre de la même page : c'est l'affaire du navigateur.
  if (url.hash && url.pathname + url.search === location.pathname + location.search) return
  if (!inside(url)) return
  event.preventDefault()
  // Un menu ou une fenêtre qui n'appartient pas à la page resterait ouvert par-dessus la suivante.
  link.closest<HTMLElement>('[popover]')?.hidePopover()
  link.closest('dialog')?.close()
  go(link.href)
}

const here = (turn: number): Address => ({
  path: location.pathname,
  search: location.search,
  turn,
})

/** L'adresse de la page montrée. La précédente reste à l'écran tant que la suivante se prépare. */
export function useAddress(): Address {
  const [address, setAddress] = useState(() => here(0))
  const shown = useRef(address)

  useEffect(() => {
    const visit = () => {
      shown.current = here(shown.current.turn + 1)
      startTransition(() => setAddress(shown.current))
    }
    const back = () => {
      // Une conversation ou une ancre de la même page a son propre suivi.
      if (location.pathname !== shown.current.path || location.search !== shown.current.search)
        visit()
    }
    document.addEventListener('click', follow)
    addEventListener(GO, visit)
    addEventListener('popstate', back)
    return () => {
      document.removeEventListener('click', follow)
      removeEventListener(GO, visit)
      removeEventListener('popstate', back)
    }
  }, [])

  // Après l'affichage : en haut de la page, ou à l'ancre demandée, et le lecteur d'écran avec.
  useEffect(() => {
    if (address.turn === 0) return
    const target = location.hash && document.getElementById(location.hash.slice(1))
    if (target) target.scrollIntoView()
    else scrollTo(0, 0)
    document.getElementById('contenu')?.focus({ preventScroll: true })
  }, [address])

  return address
}
