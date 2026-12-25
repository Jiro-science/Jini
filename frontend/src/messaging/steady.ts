import { useCallback, useLayoutEffect, useRef, useState } from 'react'

// Une nouveauté ne redessine que ce qui change : une ligne ou une bulle garde les mêmes propriétés.

/** Une fonction qui ne change jamais, mais fait toujours ce que dit le dernier affichage. */
export function useSteady<A extends unknown[], R>(task: (...args: A) => R): (...args: A) => R {
  const latest = useRef(task)
  useLayoutEffect(() => {
    latest.current = task
  })
  return useCallback((...args: A) => latest.current(...args), [])
}

/** Les éléments relus identiques gardent leur place en mémoire, donc leur dessin. */
export function share<T extends { id: string }>(before: readonly T[], after: T[]): T[] {
  const known = new Map(before.map((item) => [item.id, item]))
  return after.map((item) => {
    const old = known.get(item.id)
    return old && JSON.stringify(old) === JSON.stringify(item) ? old : item
  })
}

const STEP = 40

/** Une longue liste ne dessine que son début, et la suite quand on s'en approche. */
export function useGrowing(total: number): [number, (mark: HTMLElement | null) => void] {
  const [count, setCount] = useState(STEP)
  const watch = useRef<IntersectionObserver | null>(null)
  const mark = useCallback((element: HTMLElement | null) => {
    watch.current?.disconnect()
    if (!element) return
    watch.current = new IntersectionObserver(
      ([seen]) => seen?.isIntersecting && setCount((n) => n + STEP),
      { root: element.closest('.conversations-list'), rootMargin: '800px' },
    )
    watch.current.observe(element)
  }, [])
  return [Math.min(count, total), mark]
}
