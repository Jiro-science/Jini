import { useRef, type PointerEvent } from 'react'

// Gestes du doigt sur un message : appui long (menu) et glissé vers la droite (répondre). Tout ce
// qu'ils font existe aussi dans le menu du message.

const HOLD = 500
// Avant cette distance, le doigt n'a pas choisi : il peut encore appuyer ou faire défiler.
const START = 10
const REPLY_AT = 56
const FARTHEST = 80
// Le bord gauche appartient au téléphone (page précédente).
const EDGE = 24

type Hold = { timer: number }
type Drag = { id: number; x: number; y: number; moving: boolean; ready: boolean }

export function useTouch({ onHold, onSwipe }: { onHold?: () => void; onSwipe?: () => void }) {
  const hold = useRef<Hold | null>(null)
  const drag = useRef<Drag | null>(null)

  function release() {
    if (hold.current) window.clearTimeout(hold.current.timer)
    hold.current = null
  }

  function settle(row: HTMLElement) {
    drag.current = null
    delete row.dataset.swipe
    row.style.removeProperty('--swipe')
  }

  if (!onHold && !onSwipe) return {}
  return {
    onPointerDown: (event: PointerEvent<HTMLElement>) => {
      release()
      // Un second doigt (agrandir la page) annule tout.
      if (drag.current) return settle(event.currentTarget)
      if (event.pointerType !== 'touch' || !event.isPrimary) return
      if (onHold && !(event.target as Element).closest('a, button')) {
        const timer = window.setTimeout(() => {
          hold.current = null
          drag.current = null
          onHold()
        }, HOLD)
        hold.current = { timer }
      }
      const { pointerId: id, clientX: x, clientY: y } = event
      drag.current = { id, x, y, moving: false, ready: false }
    },
    onPointerMove: (event: PointerEvent<HTMLElement>) => {
      const from = drag.current
      if (!from || from.id !== event.pointerId) return
      const [dx, dy] = [event.clientX - from.x, event.clientY - from.y]
      if (!from.moving) {
        if (Math.hypot(dx, dy) <= START) return
        release()
        if (!onSwipe || from.x < EDGE || dx < 1.5 * Math.abs(dy)) {
          drag.current = null
          return
        }
        from.moving = true
        event.currentTarget.setPointerCapture(event.pointerId)
      }
      const ready = dx >= REPLY_AT
      if (ready && !from.ready) navigator.vibrate?.(10)
      from.ready = ready
      event.currentTarget.dataset.swipe = ready ? 'ready' : 'moving'
      event.currentTarget.style.setProperty('--swipe', `${Math.min(Math.max(dx, 0), FARTHEST)}px`)
    },
    onPointerUp: (event: PointerEvent<HTMLElement>) => {
      release()
      const answered = drag.current?.ready
      settle(event.currentTarget)
      if (answered) onSwipe?.()
    },
    onPointerCancel: (event: PointerEvent<HTMLElement>) => {
      release()
      settle(event.currentTarget)
    },
  }
}
