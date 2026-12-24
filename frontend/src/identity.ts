// Une action sensible demande une identité confirmée depuis peu (ADR-0062). Le serveur l'a refusée
// avant tout traitement : une fois la personne reconnue, la même demande repart, une seule fois.

export const IDENTITY_EVENT = 'jini:identity'

type Answer = (confirmed: boolean) => void
let waiting: { promise: Promise<boolean>; answer: Answer } | null = null

/** Demande à la personne de confirmer que c'est bien elle. Plusieurs demandes : une fenêtre. */
export function confirmIdentity(): Promise<boolean> {
  if (waiting) return waiting.promise
  let answer: Answer = () => undefined
  const promise = new Promise<boolean>((resolve) => (answer = resolve))
  waiting = { promise, answer }
  // `Reconnect` répond en annulant l'événement ; sans lui, personne ne répondrait jamais.
  if (window.dispatchEvent(new Event(IDENTITY_EVENT, { cancelable: true }))) settleIdentity(false)
  return promise
}

export function settleIdentity(confirmed: boolean): void {
  waiting?.answer(confirmed)
  waiting = null
}
