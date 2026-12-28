import { createContext, useContext, useState } from 'react'
import type { ReactNode } from 'react'
import Viewer from '../components/viewer/Viewer.tsx'

export interface ViewerTarget {
  name: string
  page?: number
  // Text to highlight on that page.
  passage?: string
}

const ViewerContext = createContext<((target: ViewerTarget) => void) | undefined>(undefined)

/** Lets any view open a document over the page, and close it again without losing its place. */
export function ViewerProvider({ documents, children }: { documents: string[]; children: ReactNode }) {
  const [target, setTarget] = useState<ViewerTarget | null>(null)
  return (
    <ViewerContext.Provider value={setTarget}>
      {children}
      {target && <Viewer target={target} documents={documents} onClose={() => setTarget(null)} />}
    </ViewerContext.Provider>
  )
}

/** Returns the function that opens a document. */
export function useViewer(): (target: ViewerTarget) => void {
  const open = useContext(ViewerContext)
  if (!open) {
    throw new Error('useViewer must be used within a ViewerProvider')
  }
  return open
}
