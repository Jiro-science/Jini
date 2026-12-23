import { useCallback, useEffect, useState } from 'react'

// Trois façons d'afficher la messagerie (ADR-0054) : plein écran, panneau à côté d'une page de
// Jini, fenêtre à part. Le choix est une préférence de cet appareil. Entre fenêtres, seulement
// Jini : une autre origine ne peut ni lire ni écrire ce qui suit.

export type Display = 'full' | 'panel' | 'window'

export const FULL_PATH = '/messagerie'
export const WINDOW_PATH = '/messagerie/fenetre'
/** Place pour une page de Jini et le panneau côte à côte ; en dessous, plein écran. */
const WIDE = '(min-width: 75rem)'
export const PANEL_WIDTH = { min: 320, max: 640, start: 420 }

const DISPLAY = 'jini-messaging-display'
const WIDTH = 'jini-messaging-panel-width'
const OPEN = 'jini-messaging-panel-open'
const PLACE = 'jini-messaging-panel-place'
const BACK = 'jini-messaging-back'
const RETURNED = 'jini-messaging-returned'
const MAIN = 'jini-principale'
const APART = 'jini-messagerie'

// Navigation privée stricte : le choix ne se retient pas, le reste marche.
function read(store: 'localStorage' | 'sessionStorage', key: string): string | null {
  try {
    return window[store].getItem(key)
  } catch {
    return null
  }
}
function keep(store: 'localStorage' | 'sessionStorage', key: string, value: string) {
  try {
    window[store].setItem(key, value)
  } catch {
    // Rien à faire.
  }
}

export function savedDisplay(): Display {
  const found = read('localStorage', DISPLAY)
  return found === 'panel' || found === 'window' ? found : 'full'
}

export const savedWidth = () => {
  const found = Number(read('localStorage', WIDTH))
  return found >= PANEL_WIDTH.min && found <= PANEL_WIDTH.max ? found : PANEL_WIDTH.start
}
export const saveWidth = (width: number) => keep('localStorage', WIDTH, String(Math.round(width)))

// --- Conversation ouverte : dans l'ancre de l'adresse, ou à part pour le panneau ---

export type Place = { conversation: string | null; thread: string | null }

/** « conversation » ou « conversation:fil ». */
const encode = ({ conversation, thread }: Place) =>
  thread ? `${conversation}:${thread}` : (conversation ?? '')

function decode(text: string): Place {
  const [conversation, thread] = text.split(':')
  return { conversation: conversation || null, thread: thread || null }
}

const address = (path: string, place: Place) => {
  const opened = encode(place)
  return opened ? `${path}#${opened}` : path
}

export const currentPlace = (display: Display): Place =>
  decode(
    display === 'panel' ? (read('sessionStorage', PLACE) ?? '') : window.location.hash.slice(1),
  )

export function savePlace(display: Display, place: Place) {
  if (display === 'panel') keep('sessionStorage', PLACE, encode(place))
  else
    window.history.pushState(
      null,
      '',
      address(display === 'window' ? WINDOW_PATH : FULL_PATH, place),
    )
}

// --- Passer d'un affichage à l'autre ---

/** Page de Jini d'où l'on a ouvert la messagerie, dans cet onglet. */
export function backPage(): string {
  const found = read('sessionStorage', BACK) ?? '/'
  return /^\/(?!\/)/.test(found) ? found : '/'
}

/** Faux si le navigateur a bloqué la fenêtre. */
function openApart(place: Place): boolean {
  window.name = MAIN
  const apart = window.open('', APART, 'popup,width=480,height=820')
  if (!apart) return false
  try {
    // Déjà ouverte sur cette conversation : on la montre sans la recharger.
    const wanted = address(WINDOW_PATH, place)
    if (apart.location.pathname + apart.location.hash !== wanted) apart.location.href = wanted
  } catch {
    return false
  }
  apart.focus()
  return true
}

function openPanel(place: Place) {
  keep('sessionStorage', PLACE, encode(place))
  keep('sessionStorage', OPEN, '1')
}

/** Change d'affichage en gardant la conversation ouverte. Rend une phrase si c'est impossible. */
export function switchTo(from: Display, to: Display): string | null {
  const place = currentPlace(from)
  if (to === 'window' && !openApart(place))
    return 'Votre navigateur a bloqué la fenêtre. Autorisez les fenêtres de Jini, puis réessayez.'
  keep('localStorage', DISPLAY, to)
  if (to === 'full') window.location.assign(address(FULL_PATH, place))
  else if (to === 'panel') {
    openPanel(place)
    if (from === 'full') window.location.assign(backPage())
  } else if (from === 'full') window.location.assign(backPage())
  return null
}

/** « Remettre dans Jini » : la fenêtre se ferme, la messagerie revient dans la page principale. */
export function returnToJini() {
  const place = currentPlace('window')
  keep('localStorage', DISPLAY, 'panel')
  try {
    const main = window.opener as Window | null
    if (main && !main.closed) {
      main.sessionStorage.setItem(PLACE, encode(place))
      main.sessionStorage.setItem(OPEN, '1')
      main.dispatchEvent(new Event(RETURNED))
      main.focus()
      window.close()
      return
    }
  } catch {
    // Ouverte par une page qui n'est pas Jini, ou partie ailleurs.
  }
  window.location.assign(address(FULL_PATH, place))
}

/** Depuis la fenêtre à part, une carte s'ouvre dans la page principale, rouverte au besoin. */
export function openInMain(path: string) {
  window.open(path, MAIN)
}

/** Le panneau, sur une page de Jini. */
export function usePanel(path: string) {
  const [open, setOpen] = useState(() => read('sessionStorage', OPEN) === '1')
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches)
  // Change quand la conversation vient d'ailleurs : le panneau la relit.
  const [turn, setTurn] = useState(0)
  const elsewhere = path !== FULL_PATH && path !== WINDOW_PATH

  useEffect(() => {
    const query = window.matchMedia(WIDE)
    const resized = () => setWide(query.matches)
    const returned = () => {
      if (!elsewhere) return
      if (!query.matches) {
        window.location.assign(address(FULL_PATH, currentPlace('panel')))
        return
      }
      setOpen(true)
      setTurn((n) => n + 1)
    }
    query.addEventListener('change', resized)
    window.addEventListener(RETURNED, returned)
    return () => {
      query.removeEventListener('change', resized)
      window.removeEventListener(RETURNED, returned)
    }
  }, [elsewhere])

  const close = useCallback(() => {
    keep('sessionStorage', OPEN, '')
    setOpen(false)
  }, [])

  /** « Messagerie » dans le menu : l'affichage choisi. Faux : suivre le lien. */
  const show = useCallback((): boolean => {
    const display = savedDisplay()
    // Noté seulement en ouvrant la messagerie : rien dans l'onglet pour qui ne s'en sert pas.
    if (elsewhere) keep('sessionStorage', BACK, path)
    if (display === 'window') return openApart({ conversation: null, thread: null })
    if (display === 'full' || !wide || !elsewhere) return false
    keep('sessionStorage', OPEN, '1')
    setOpen(true)
    return true
  }, [wide, elsewhere, path])

  return { shown: open && wide && elsewhere, turn, close, show }
}
