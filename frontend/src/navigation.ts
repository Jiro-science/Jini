import {
  startTransition,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from 'react'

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

// Retour arrière : chaque entrée de l'historique garde sa hauteur de lecture et ses choix (filtre,
// lignes montrées), en mémoire vive : la déconnexion recharge Jini, donc les oublie.
type Kept = { y: number; choices: Map<string, unknown> }
const entries = new Map<string, Kept>()

function currentKey(): string {
  const state = history.state as { k?: string } | null
  if (state?.k) return state.k
  const k = crypto.randomUUID()
  history.replaceState({ ...state, k }, '')
  return k
}
let shownKey = currentKey()

function entry(key: string): Kept {
  const found = entries.get(key)
  if (found) return found
  const made = { y: 0, choices: new Map<string, unknown>() }
  entries.set(key, made)
  return made
}

/** `useState` retrouvé au retour arrière sur la même page. */
export function useKeptState<T>(name: string, initial: T): [T, Dispatch<SetStateAction<T>>] {
  const [choices] = useState(() => entry(shownKey).choices)
  const [value, setValue] = useState<T>(() =>
    choices.has(name) ? (choices.get(name) as T) : initial,
  )
  useEffect(() => {
    choices.set(name, value)
  }, [choices, name, value])
  return [value, setValue]
}

/** Redescend où l'on était, dès que la page est assez longue ; un geste de la personne l'arrête. */
function returnTo(y: number): void {
  const content = document.getElementById('contenu')
  const reached = () => document.documentElement.scrollHeight - innerHeight >= y - 1
  scrollTo(0, y)
  if (!content || reached()) return
  const watch = new ResizeObserver(() => {
    scrollTo(0, y)
    if (reached()) stop()
  })
  const gestures = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const
  const stop = () => {
    watch.disconnect()
    window.clearTimeout(limit)
    for (const gesture of gestures) removeEventListener(gesture, stop)
  }
  const limit = window.setTimeout(stop, 3000)
  watch.observe(content)
  for (const gesture of gestures) addEventListener(gesture, stop, { passive: true, once: true })
}

/** Ouvre une page de Jini. */
export function go(href: string): void {
  const url = new URL(href, location.href)
  if (!inside(url)) return location.assign(href)
  entry(shownKey).y = scrollY
  // Une page a pu réécrire son adresse, et la clé avec.
  history.replaceState({ ...(history.state as object | null), k: shownKey }, '')
  // Un rechargement reste l'affaire du navigateur ; le reste, de Jini.
  history.scrollRestoration = 'manual'
  history.pushState({ k: crypto.randomUUID() }, '', url)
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

/** Au-delà, la page suivante s'affiche avec ce qu'elle a, et la forme de ce qui manque. */
const PATIENCE = 600

/** L'adresse de la page montrée. La précédente reste à l'écran tant que la suivante se prépare :
 * son code, et les données que lit `prepare`. */
export function useAddress(prepare: (path: string) => Promise<unknown>): Address {
  const [address, setAddress] = useState(() => here(0))
  const shown = useRef(address)
  const returning = useRef(false)

  useEffect(() => {
    const visit = () => {
      shownKey = currentKey()
      const next = here(shown.current.turn + 1)
      shown.current = next
      const show = () => {
        // Une autre page demandée entre-temps : elle seule s'affichera.
        if (shown.current !== next) return
        delete document.documentElement.dataset.going
        startTransition(() => setAddress(next))
      }
      document.documentElement.dataset.going = ''
      document.documentElement.dataset.moved = ''
      const limit = new Promise((resolve) => window.setTimeout(resolve, PATIENCE))
      void Promise.race([prepare(next.path), limit]).then(show)
    }
    const back = () => {
      // Une conversation ou une ancre de la même page a son propre suivi.
      if (location.pathname === shown.current.path && location.search === shown.current.search)
        return
      entry(shownKey).y = scrollY
      returning.current = true
      visit()
    }
    const leave = () => {
      history.scrollRestoration = 'auto'
    }
    document.addEventListener('click', follow)
    addEventListener(GO, visit)
    addEventListener('popstate', back)
    addEventListener('pagehide', leave)
    return () => {
      document.removeEventListener('click', follow)
      removeEventListener(GO, visit)
      removeEventListener('popstate', back)
      removeEventListener('pagehide', leave)
    }
  }, [prepare])

  // Avec l'affichage : où l'on était au retour, sinon en haut ou à l'ancre demandée ; et le lecteur
  // d'écran avec.
  useLayoutEffect(() => {
    if (address.turn === 0) return
    const target = location.hash && document.getElementById(location.hash.slice(1))
    if (returning.current) returnTo(entry(shownKey).y)
    else if (target) target.scrollIntoView()
    else scrollTo(0, 0)
    returning.current = false
    document.getElementById('contenu')?.focus({ preventScroll: true })
  }, [address])

  return address
}
