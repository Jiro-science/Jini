import { useEffect, useRef } from 'react'

import { fetchUnread } from './api'
import { NotSignedInError } from '../api'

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

const listeners = new Set<Listener>()
let source: EventSource | null = null
let retry: number | undefined
let hiding: number | undefined

function emit(event: LiveEvent) {
  for (const listener of listeners) listener(event)
}

function connect() {
  window.clearTimeout(retry)
  if (source || listeners.size === 0) return
  const opened = new EventSource('/api/messaging/stream')
  source = opened
  opened.onmessage = (message: MessageEvent<string>) => {
    try {
      emit(JSON.parse(message.data) as LiveEvent)
    } catch {
      // Un événement illisible n'arrête pas les suivants.
    }
  }
  opened.onerror = () => {
    // Coupure : le navigateur se reconnecte seul. Refus (session finie…) : il abandonne.
    if (opened.readyState !== EventSource.CLOSED || source !== opened) return
    source = null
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
