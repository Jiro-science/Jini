// Ce que les pages ont déjà lu, pour les remontrer tout de suite pendant qu'elles se relisent.
// En mémoire vive seulement, jamais dans le navigateur : une page rechargée n'en garde rien. Vidée à
// chaque enregistrement (sinon on relirait un ancien montant), à la déconnexion et au changement de
// compte.

const MAX_AGE = 10 * 60_000

const kept = new Map<string, { body: unknown; at: number }>()
/** Change à chaque vidage : une réponse demandée avant n'est plus gardée. */
let age = 0
/** Vrai le temps de lancer une lecture dans la mémoire, sans demande au serveur. */
let recalling = false
/** Il manquait une réponse : une page ne se montre pas à moitié (une liste vide au lieu d'inconnue). */
let missing = false

/** Lectures parties avant que la page ne les demande (`preload.ts`) : elle prend leur réponse. */
const EARLY = 5_000
const early = new Map<string, { body: Promise<unknown>; at: number }>()
let ahead = false

class NothingKept extends Error {}

export const memoryAge = () => age

export function keep(path: string, body: unknown, asked: number): void {
  if (asked === age) kept.set(path, { body, at: Date.now() })
}

export function forget(): void {
  age += 1
  kept.clear()
  early.clear()
}

/** Ce qui est gardé pour ce chemin ; undefined si rien, ou si c'est trop vieux. */
export function peek(path: string): unknown {
  const found = kept.get(path)
  return found && Date.now() - found.at < MAX_AGE ? found.body : undefined
}

/** Lance des lectures d'avance ; `load` les lance sans attendre. Rendu quand la page aurait de quoi
 * s'afficher ; un refus ne se dit pas ici, il se redira à la page. */
export function readAhead(load: () => Promise<unknown>[]): Promise<unknown> {
  ahead = true
  try {
    return Promise.allSettled(load())
  } finally {
    ahead = false
  }
}

/** Le chemin est-il demandé d'avance ? Alors, sans prolonger la session : personne n'a rien ouvert. */
export const isAhead = () => ahead

/** Déjà demandé d'avance, ou lu à l'instant : inutile d'y revenir. */
export function known(path: string): boolean {
  const waiting = early.get(path)
  if (waiting && Date.now() - waiting.at < EARLY) return true
  const found = kept.get(path)
  return found !== undefined && Date.now() - found.at < EARLY * 6
}

export function expect(path: string, body: Promise<unknown>): void {
  body.catch(() => undefined)
  early.set(path, { body, at: Date.now() })
}
export const expected = (path: string): Promise<unknown> | undefined => early.get(path)?.body

/** La réponse demandée d'avance, une seule fois ; la suivante revient au serveur. */
export function collect(path: string): Promise<unknown> | undefined {
  const found = early.get(path)
  early.delete(path)
  return found && Date.now() - found.at < EARLY ? found.body : undefined
}

/** Pendant une lecture en mémoire : la réponse gardée, ou une erreur. Undefined sinon. */
export function recalled(path: string): { body: unknown } | undefined {
  if (!recalling) return undefined
  const body = peek(path)
  if (body === undefined) {
    missing = true
    throw new NothingKept()
  }
  return { body }
}

/** Une lecture en mémoire ne va jamais au serveur. */
export function onlyFromMemory(): void {
  if (recalling) throw new NothingKept()
}

/**
 * Montre d'abord ce qui est gardé, puis ce que répond le serveur. `load` doit lancer ses lectures
 * sans attendre : c'est à ce moment qu'elles vont dans la mémoire.
 */
export async function show<T>(load: () => Promise<T>, then: (found: T) => void): Promise<void> {
  recalling = true
  missing = false
  let known: Promise<T>
  try {
    known = load()
  } finally {
    recalling = false
  }
  const whole = !missing
  await known.then(
    (found) => {
      if (whole) then(found)
    },
    () => undefined,
  )
  then(await load())
}
