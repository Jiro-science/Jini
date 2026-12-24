// Serveur très demandé (503 avec `Retry-After`) : Jini refuse alors avant tout traitement, donc la
// même demande se renvoie sans risque de doublon. La personne attend un peu, elle ne perd rien.

import { onlyFromMemory } from './memory'

const ATTEMPTS = 8

function pause(milliseconds: number, signal?: AbortSignal | null): Promise<void> {
  return new Promise((resolve, reject) => {
    const stop = () => {
      window.clearTimeout(timer)
      reject(signal?.reason)
    }
    const timer = window.setTimeout(() => {
      signal?.removeEventListener('abort', stop)
      resolve()
    }, milliseconds)
    if (signal?.aborted) stop()
    else signal?.addEventListener('abort', stop, { once: true })
  })
}

/** `fetch`, avec quelques nouveaux essais tant que le serveur se dit chargé. */
export async function call(path: string, init: RequestInit = {}): Promise<Response> {
  onlyFromMemory()
  for (let attempt = 1; ; attempt += 1) {
    const response = await fetch(path, init)
    const wait = Number(response.headers.get('Retry-After'))
    if (response.status !== 503 || !wait || attempt === ATTEMPTS) return response
    // Un délai différent pour chacun : tout le monde ne revient pas au même instant.
    await pause(wait * 1000 * (0.5 + Math.random()), init.signal)
  }
}
