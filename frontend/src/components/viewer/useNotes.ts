import { useCallback, useEffect, useState } from 'react'
import { saveNotes } from '../../api/client.ts'

const PAUSE_MS = 600

// Kept outside the component, so closing a document can't lose what isn't saved yet.
const unsaved = new Map<string, string>()
const saving = new Map<string, Promise<void>>()

/** Saves the newest text, one request at a time so that an older one can't win. */
function save(name: string): Promise<void> {
  const running = saving.get(name)
  if (running) return running
  const run = (async () => {
    for (let text = unsaved.get(name); text !== undefined; text = unsaved.get(name)) {
      await saveNotes(name, text)
      if (unsaved.get(name) === text) unsaved.delete(name)
    }
  })().finally(() => saving.delete(name))
  saving.set(name, run)
  return run
}

export type NotesStatus = 'saved' | 'saving' | 'failed'

/** A document's notes, saved while they are written. `stored` is undefined until it has loaded. */
export function useNotes(name: string, stored: string | undefined) {
  const [written, setWritten] = useState(() => unsaved.get(name))
  const [status, setStatus] = useState<NotesStatus>(written === undefined ? 'saved' : 'saving')
  const text = written ?? stored ?? ''

  const saveNow = useCallback(() => {
    setStatus('saving')
    save(name).then(
      () => setStatus('saved'),
      () => setStatus('failed'),
    )
  }, [name])

  // Wait for a pause in the writing.
  useEffect(() => {
    if (written === undefined) return
    const timer = setTimeout(saveNow, PAUSE_MS)
    return () => clearTimeout(timer)
  }, [written, saveNow])

  useEffect(() => {
    // The page may be closing, so this can't wait for a request that is still running.
    const leave = () => {
      const rest = unsaved.get(name)
      if (rest !== undefined) saveNotes(name, rest, true).catch(() => {})
    }
    window.addEventListener('pagehide', leave)
    return () => {
      window.removeEventListener('pagehide', leave)
      save(name).catch(() => {})
    }
  }, [name])

  function write(next: string) {
    unsaved.set(name, next)
    setWritten(next)
    setStatus('saving')
  }

  return { text, status, write, saveNow }
}
