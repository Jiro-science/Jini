import { useState, type KeyboardEvent, type PointerEvent } from 'react'

import type { Account } from '../api'
import Messaging from '../pages/Messaging'
import { PANEL_WIDTH, savedWidth, saveWidth } from './display'

const STEP = 24
const within = (width: number) => Math.min(PANEL_WIDTH.max, Math.max(PANEL_WIDTH.min, width))

/** La messagerie à droite d'une page de Jini ; le bord gauche règle la largeur. */
export default function Panel({ account, onClose }: { account: Account; onClose: () => void }) {
  const [width, setWidth] = useState(savedWidth)

  function drag(event: PointerEvent<HTMLDivElement>) {
    if (event.currentTarget.hasPointerCapture(event.pointerId))
      setWidth(within(window.innerWidth - event.clientX))
  }

  function step(event: KeyboardEvent) {
    const by = event.key === 'ArrowLeft' ? STEP : event.key === 'ArrowRight' ? -STEP : 0
    if (!by) return
    event.preventDefault()
    const next = within(width + by)
    setWidth(next)
    saveWidth(next)
  }

  return (
    <aside
      className="messaging-panel"
      aria-label="Messagerie"
      style={{ width }}
      data-testid="messaging-panel"
    >
      <div
        className="panel-edge"
        role="separator"
        tabIndex={0}
        aria-label="Largeur de la messagerie"
        aria-orientation="vertical"
        aria-valuemin={PANEL_WIDTH.min}
        aria-valuemax={PANEL_WIDTH.max}
        aria-valuenow={Math.round(width)}
        onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
        onPointerMove={drag}
        onPointerUp={() => saveWidth(width)}
        onKeyDown={step}
        data-testid="panel-edge"
      />
      <Messaging account={account} display="panel" onClose={onClose} />
    </aside>
  )
}
