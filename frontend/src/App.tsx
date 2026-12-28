import { useCallback, useEffect, useState } from 'react'
import { getStatus } from './api/client.ts'
import type { StatusDetails } from './api/types.ts'
import { useTheme } from './context/ThemeContext.tsx'
import { ViewerProvider } from './context/ViewerContext.tsx'
import ChatView from './components/ChatView.tsx'
import QuizView from './components/QuizView.tsx'
import SummarizeView from './components/SummarizeView.tsx'
import DocumentsView from './components/DocumentsView.tsx'
import type { Chosen } from './components/shared/DocumentPicker.tsx'

type ViewId = 'ask' | 'quiz' | 'summarize' | 'documents'

const VIEWS: [ViewId, string][] = [
  ['ask', 'Ask'],
  ['quiz', 'Quiz'],
  ['summarize', 'Summarize'],
  ['documents', 'Documents'],
]

const STATUS_POLL_INTERVAL_MS = 30000
// A free server stays awake while it is being asked. A tab left open in the background may do
// that for a while, so its documents aren't forgotten, but not for days.
const HIDDEN_POLL_LIMIT_MS = 60 * 60 * 1000

export default function App() {
  const [view, setView] = useState<ViewId | null>(null)
  const [status, setStatus] = useState<StatusDetails | null>(null)
  const [offline, setOffline] = useState(false)
  const [chosen, setChosen] = useState<Chosen>()
  const { theme, toggleTheme, easyFont, toggleFont } = useTheme()

  const refreshStatus = useCallback(async () => {
    try {
      const { details } = await getStatus()
      setStatus(details)
      setOffline(false)
      // Open on the documents page only when there is nothing to ask about yet.
      setView((current) => current ?? (details.has_documents ? 'ask' : 'documents'))
    } catch {
      setOffline(true)
      setView((current) => current ?? 'ask')
    }
  }, [])

  useEffect(() => {
    refreshStatus()
    let hiddenSince = 0
    const interval = setInterval(() => {
      if (!hiddenSince || Date.now() - hiddenSince < HIDDEN_POLL_LIMIT_MS) refreshStatus()
    }, STATUS_POLL_INTERVAL_MS)
    const handleVisibility = () => {
      hiddenSince = document.hidden ? Date.now() : 0
      if (!document.hidden) refreshStatus()
    }
    document.addEventListener('visibilitychange', handleVisibility)
    return () => {
      clearInterval(interval)
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [refreshStatus])

  const documents = status?.indexed_documents ?? []
  const choice = { documents, chosen, onChoose: setChosen }
  const openDocuments = () => setView('documents')

  return (
    <ViewerProvider documents={documents}>
      <header className="topbar">
        <span className="wordmark">Inkling</span>
        <nav>
          {VIEWS.map(([id, label]) => (
            <button
              key={id}
              type="button"
              className="tab"
              aria-current={view === id ? 'page' : undefined}
              onClick={() => setView(id)}
            >
              {label}
            </button>
          ))}
        </nav>
        <div className="look">
          <button type="button" className="link" aria-pressed={easyFont} onClick={toggleFont}>
            Dyslexia font
          </button>
          <button type="button" className="link" onClick={toggleTheme}>
            {theme === 'dark' ? 'Light mode' : 'Dark mode'}
          </button>
        </div>
      </header>

      {offline && (
        <p className="offline" role="alert">
          Can’t reach the Inkling server. Check that it is running.
        </p>
      )}

      {/* Views stay mounted, so uploads, answers and summaries survive switching tabs. */}
      <main>
        <section hidden={view !== 'ask'}>
          <ChatView {...choice} model={status?.model} onAddDocuments={openDocuments} />
        </section>
        <section hidden={view !== 'quiz'}>
          <QuizView {...choice} onAddDocuments={openDocuments} />
        </section>
        <section hidden={view !== 'summarize'}>
          <SummarizeView {...choice} onAddDocuments={openDocuments} />
        </section>
        <section hidden={view !== 'documents'}>
          <DocumentsView documents={documents} status={status} onChange={refreshStatus} />
        </section>
      </main>
    </ViewerProvider>
  )
}
