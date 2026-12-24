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

class NothingKept extends Error {}

export const memoryAge = () => age

export function keep(path: string, body: unknown, asked: number): void {
  if (asked === age) kept.set(path, { body, at: Date.now() })
}

export function forget(): void {
  age += 1
  kept.clear()
}

/** Ce qui est gardé pour ce chemin ; undefined si rien, ou si c'est trop vieux. */
export function peek(path: string): unknown {
  const found = kept.get(path)
  return found && Date.now() - found.at < MAX_AGE ? found.body : undefined
}

/** Pendant une lecture en mémoire : la réponse gardée, ou une erreur. Undefined sinon. */
export function recalled(path: string): { body: unknown } | undefined {
  if (!recalling) return undefined
  const body = peek(path)
  if (body === undefined) throw new NothingKept()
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
  let known: Promise<T>
  try {
    known = load()
  } finally {
    recalling = false
  }
  await known.then(then, () => undefined)
  then(await load())
}
