import { useEffect, useId } from 'react'
import { canSpeak, read, stopReading, useReading, useVoiceless } from './speech.ts'

/** Reads text with the browser's own voice. `getText` is called when the reading starts. */
export default function ReadAloud({ getText }: { getText: () => string }) {
  const id = useId()
  const reading = useReading() === id
  const voiceless = useVoiceless()

  // Leaving the text ends its reading.
  useEffect(() => () => stopReading(id), [id])

  if (!canSpeak) return null
  if (voiceless) return <small className="quiet">This browser has no voice to read with.</small>
  return (
    <button type="button" className="link" onClick={() => (reading ? stopReading() : read(id, getText()))}>
      {reading ? 'Stop reading' : 'Read aloud'}
    </button>
  )
}
