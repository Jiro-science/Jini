import { useCallback, useEffect, useRef } from 'react'

import { fetchUnread } from './api'
import { ApiError, NotSignedInError } from '../api'

// Nouveautés en direct (SSE). Un événement ne porte que des identifiants : la page relit ensuite
// ce qu'elle a le droit de voir. Une seule connexion par page, fermée une minute après que
// l'onglet est caché : « En ligne » veut dire « Jini est sous ses yeux ».

export type LiveEvent = {
  kind: 'message' | 'changed' | 'read' | 'typing' | 'conversation' | 'presence' | 'resync' | 'later'
  conversation?: string
  by?: string
  message?: string
  /** Fil où le message est écrit. */
  thread?: string
}
type Listener = (event: LiveEvent) => void

const HIDDEN_AFTER = 60_000
const RETRY_AFTER = 5_000
// Le serveur donne signe de vie toutes les 20 secondes : au-delà, la connexion est morte sans que
// le navigateur le sache (réseau du téléphone, serveur redémarré).
const SILENT_AFTER = 55_000
// Relecture ratée : nouvel essai, de plus en plus espacé.
const FIRST_RETRY = 2_000
const LAST_RETRY = 30_000

const listeners = new Set<Listener>()
let source: EventSource | null = null
let retry: number | undefined
let hiding: number | undefined
let silence: number | undefined
// Déjà connectée une fois : ce qui s'est passé pendant une coupure n'est jamais renvoyé.
let interrupted = false

function emit(event: LiveEvent) {
  for (const listener of listeners) listener(event)
}

function stillAlive() {
  window.clearTimeout(silence)
  silence = window.setTimeout(() => {
    disconnect()
    connect()
  }, SILENT_AFTER)
}

function connect() {
  window.clearTimeout(retry)
  if (source || listeners.size === 0) return
  const opened = new EventSource('/api/messaging/stream')
  source = opened
  stillAlive()
  opened.onopen = () => {
    stillAlive()
    if (interrupted) emit({ kind: 'resync' })
    interrupted = true
  }
  opened.onmessage = (message: MessageEvent<string>) => {
    stillAlive()
    try {
      const event = JSON.parse(message.data) as LiveEvent | { kind: 'alive' }
      if (event.kind !== 'alive') emit(event)
    } catch {
      // Un événement illisible n'arrête pas les suivants.
    }
  }
  opened.onerror = () => {
    // Coupure : le navigateur se reconnecte seul. Refus (session finie…) : il abandonne.
    if (opened.readyState !== EventSource.CLOSED || source !== opened) return
    source = null
    window.clearTimeout(silence)
    fetchUnread()
      .then(() => {
        retry = window.setTimeout(connect, RETRY_AFTER)
      })
      .catch((error: unknown) => {
        if (!(error instanceof NotSignedInError)) retry = window.setTimeout(connect, RETRY_AFTER)
        emit({ kind: 'resync' })
      })
  }
}

function disconnect() {
  window.clearTimeout(retry)
  window.clearTimeout(silence)
  source?.close()
  source = null
}

document.addEventListener('visibilitychange', () => {
  window.clearTimeout(hiding)
  if (document.hidden) hiding = window.setTimeout(disconnect, HIDDEN_AFTER)
  else if (!source && listeners.size > 0) {
    connect()
    emit({ kind: 'resync' })
  }
})

export function useLive(enabled: boolean, listener: Listener) {
  const latest = useRef(listener)
  useEffect(() => {
    latest.current = listener
  })
  useEffect(() => {
    if (!enabled) return
    const forward: Listener = (event) => latest.current(event)
    listeners.add(forward)
    connect()
    return () => {
      listeners.delete(forward)
      if (listeners.size === 0) disconnect()
    }
  }, [enabled])
}

/** Relire sans rien perdre : plusieurs nouveautés d'un coup font une relecture, et une relecture
 * ratée recommence toute seule. La page ne reste donc jamais figée après une coupure. */
export function useReread(task: () => Promise<unknown>): () => void {
  const latest = useRef(task)
  const state = useRef({ running: false, again: false, wait: 0, timer: 0, gone: false })
  useEffect(() => {
    latest.current = task
  })
  useEffect(() => {
    const current = state.current
    current.gone = false
    return () => {
      current.gone = true
      window.clearTimeout(current.timer)
    }
  }, [])
  return useCallback(() => {
    const current = state.current
    const run = () => {
      window.clearTimeout(current.timer)
      if (current.gone) return
      if (current.running) {
        current.again = true
        return
      }
      current.running = true
      latest
        .current()
        .then(
          () => {
            current.wait = 0
          },
          (error: unknown) => {
            if (error instanceof NotSignedInError) return
            // Refus (conversation quittée) : recommencer n'y changerait rien.
            if (error instanceof ApiError && error.status < 500 && error.status !== 429) return
            current.wait = Math.min(current.wait * 2 || FIRST_RETRY, LAST_RETRY)
            current.timer = window.setTimeout(run, current.wait)
          },
        )
        .finally(() => {
          current.running = false
          if (!current.again) return
          current.again = false
          // Un nouvel essai déjà prévu suffit.
          if (current.wait === 0) current.timer = window.setTimeout(run, 0)
        })
    }
    run()
  }, [])
}
