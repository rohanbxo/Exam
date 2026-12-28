import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AnnotationMode, GlobalWorkerOptions, getDocument } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { EventBus, LinkTarget, PDFLinkService, PDFViewer } from 'pdfjs-dist/web/pdf_viewer.mjs'
import 'pdfjs-dist/web/pdf_viewer.css'
import { findPassage, scrollToRange, showHighlight } from './highlight.ts'

GlobalWorkerOptions.workerSrc = workerUrl

// As wide as fits, up to a comfortable reading size.
const FIT = 'auto'

interface PdfPagesProps {
  url: string
  startPage: number
  // The page the passage is on, which stays the same while the reader moves around.
  passagePage?: number
  passage?: string
  onPage: (page: number) => void
  onError: () => void
}

/** A PDF's own pages, with text that can be selected. */
export default function PdfPages({ url, startPage, passagePage, passage, onPage, onError }: PdfPagesProps) {
  const host = useRef<HTMLDivElement>(null)
  const viewer = useRef<PDFViewer>(null)
  const [page, setPage] = useState(startPage)
  const [count, setCount] = useState(0)
  // Read when the document opens. Later changes must not open it again.
  const opening = useRef({ startPage, passagePage, passage, onPage, onError })

  useEffect(() => {
    const { startPage, passagePage, passage, onPage, onError } = opening.current
    const container = document.createElement('div')
    container.className = 'pdf-scroller'
    container.tabIndex = 0
    const pages = document.createElement('div')
    pages.className = 'pdfViewer'
    container.append(pages)
    host.current?.append(container)

    const eventBus = new EventBus()
    const linkService = new PDFLinkService({ eventBus, externalLinkTarget: LinkTarget.BLANK })
    const pdfViewer = new PDFViewer({
      container,
      eventBus,
      linkService,
      annotationMode: AnnotationMode.ENABLE,
      imageResourcesPath: '/pdfjs/images/',
      removePageBorders: true,
    })
    linkService.setViewer(pdfViewer)
    viewer.current = pdfViewer

    eventBus.on('pagesinit', () => {
      pdfViewer.currentScaleValue = FIT
      pdfViewer.currentPageNumber = Math.min(startPage, pdfViewer.pagesCount)
      setCount(pdfViewer.pagesCount)
    })
    eventBus.on('pagechanging', ({ pageNumber }: { pageNumber: number }) => {
      setPage(pageNumber)
      onPage(pageNumber)
    })
    let shown = false
    eventBus.on('textlayerrendered', ({ pageNumber }: { pageNumber: number }) => {
      if (!passage || pageNumber !== passagePage) return
      const layer = container.querySelector(`[data-page-number="${pageNumber}"] .textLayer`)
      const ranges = layer ? findPassage(layer, passage) : []
      showHighlight(ranges)
      // Only the first time, because zooming draws the page again.
      if (!shown && startPage === passagePage && ranges[0]) scrollToRange(container, ranges[0])
      shown = true
    })

    const resized = new ResizeObserver(() => {
      if (pdfViewer.pagesCount && pdfViewer.currentScaleValue === FIT) pdfViewer.currentScaleValue = FIT
    })
    resized.observe(container)

    let closed = false
    const loading = getDocument({
      url,
      cMapUrl: '/pdfjs/cmaps/',
      standardFontDataUrl: '/pdfjs/standard_fonts/',
      wasmUrl: '/pdfjs/wasm/',
    })
    loading.promise.then(
      (pdf) => {
        if (closed) return
        linkService.setDocument(pdf)
        pdfViewer.setDocument(pdf)
      },
      () => {
        if (!closed) onError()
      },
    )

    return () => {
      closed = true
      resized.disconnect()
      showHighlight([])
      pdfViewer.setDocument(null)
      linkService.setDocument(null)
      loading.destroy()
      container.remove()
    }
  }, [url])

  function goToPage(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const wanted = Number(new FormData(e.currentTarget).get('page'))
    if (viewer.current && wanted) viewer.current.currentPageNumber = wanted
  }

  return (
    <div className="pdf-pages">
      <div className="pdf-host" ref={host} />
      {count === 0 && <p className="quiet opening">Opening the document…</p>}
      <form className="row" onSubmit={goToPage}>
        <label>
          Page <input key={page} name="page" type="number" min={1} max={count || 1} defaultValue={page} />
          {count > 0 && ` of ${count}`}
        </label>
        <button type="button" className="link" onClick={() => viewer.current?.decreaseScale()}>
          Smaller
        </button>
        <button type="button" className="link" onClick={() => viewer.current?.increaseScale()}>
          Larger
        </button>
      </form>
    </div>
  )
}
