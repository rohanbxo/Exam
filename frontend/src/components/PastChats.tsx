import { useEffect, useState } from 'react'
import { deleteSession, listSessions } from '../api/client.ts'
import type { SessionSummary } from '../api/types.ts'

function shortDate(iso: string): string {
  const date = new Date(iso)
  return date.toDateString() === new Date().toDateString()
    ? date.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
    : date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

interface PastChatsProps {
  currentId: string
  onOpen: (sessionId: string) => void
  onDeleteCurrent: () => void
}

/** Past chats as the contents page of an exercise book. */
export default function PastChats({ currentId, onOpen, onDeleteCurrent }: PastChatsProps) {
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    listSessions()
      .then(setSessions)
      .catch(() => setError('Could not load your past chats.'))
  }, [])

  async function handleDelete({ session_id, title }: SessionSummary) {
    if (!window.confirm(`Delete “${title ?? 'Untitled chat'}”? This cannot be undone.`)) return
    setError('')
    try {
      await deleteSession(session_id)
      setSessions((prev) => prev?.filter((s) => s.session_id !== session_id) ?? null)
      if (session_id === currentId) onDeleteCurrent()
    } catch {
      setError('Could not delete that chat.')
    }
  }

  return (
    <div className="contents">
      <h1>Past chats</h1>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {sessions?.length === 0 && <p className="quiet">Nothing here yet. Your chats are saved as you ask.</p>}
      <ul>
        {sessions?.map((session) => (
          <li key={session.session_id}>
            <button type="button" className="entry" onClick={() => onOpen(session.session_id)}>
              <span>{session.title ?? 'Untitled chat'}</span>
              <i />
              <time dateTime={session.updated_at}>{shortDate(session.updated_at)}</time>
            </button>
            <button
              type="button"
              className="link"
              aria-label={`Delete ${session.title ?? 'untitled chat'}`}
              onClick={() => handleDelete(session)}
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
