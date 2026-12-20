import { useEffect, useRef, useState, type ReactNode } from 'react'
import { getDocument, GlobalWorkerOptions, type PDFDocumentProxy } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

GlobalWorkerOptions.workerSrc = workerUrl

/**
 * Les pages d'un PDF, l'une sous l'autre, à la largeur disponible. `overlay` dessine par-dessus
 * chaque page : ses enfants se placent en pourcentages de la page. Rien du document n'est exécuté
 * (ni script, ni formulaire, ni lien) : chaque page est seulement peinte.
 */
export default function PdfPages({
  data,
  overlay,
  onReady,
}: {
  data: ArrayBuffer
  overlay?: (page: number) => ReactNode
  onReady?: (pages: number) => void
}) {
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null)
  const [failed, setFailed] = useState(false)
  const ready = useRef(onReady)

  useEffect(() => {
    // Une copie : le lecteur garde pour lui la mémoire qu'on lui confie.
    const task = getDocument({ data: data.slice(0) })
    let stopped = false
    task.promise
      .then((opened) => {
        if (stopped) return
        setPdf(opened)
        ready.current?.(opened.numPages)
      })
      .catch(() => !stopped && setFailed(true))
    return () => {
      stopped = true
      void task.destroy()
    }
  }, [data])

  if (failed) return <p role="alert">Ce document ne s'affiche pas.</p>
  if (!pdf) return <p role="status">Ouverture du document…</p>
  return (
    <div className="pdf" data-testid="pdf">
      {Array.from({ length: pdf.numPages }, (_, i) => (
        <PdfPage key={i} pdf={pdf} number={i + 1}>
          {overlay?.(i + 1)}
        </PdfPage>
      ))}
    </div>
  )
}

function PdfPage({
  pdf,
  number,
  children,
}: {
  pdf: PDFDocumentProxy
  number: number
  children: ReactNode
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [ratio, setRatio] = useState(1.414)

  useEffect(() => {
    let stopped = false
    let cancel = () => {}
    const node = canvas.current
    if (!node) return
    void (async () => {
      const page = await pdf.getPage(number)
      const base = page.getViewport({ scale: 1 })
      if (stopped) return
      setRatio(base.height / base.width)
      // Net sur les écrans fins, sans peindre plus que nécessaire.
      const width = node.parentElement?.clientWidth ?? 600
      const scale = (width / base.width) * Math.min(window.devicePixelRatio || 1, 2)
      const viewport = page.getViewport({ scale })
      node.width = Math.round(viewport.width)
      node.height = Math.round(viewport.height)
      const task = page.render({ canvas: node, viewport })
      cancel = () => task.cancel()
      await task.promise.catch(() => undefined)
    })()
    return () => {
      stopped = true
      cancel()
    }
  }, [pdf, number])

  return (
    <div className="pdf-page" data-page={number} style={{ aspectRatio: `1 / ${ratio}` }}>
      <canvas ref={canvas} aria-label={`Page ${number}`} />
      {children}
    </div>
  )
}
