import { useSyncExternalStore } from 'react'

// Chrome stops partway through long pieces, so text is spoken a sentence or so at a time.
const LONGEST = 200

export const canSpeak = 'speechSynthesis' in window

// Only one thing is read at a time, whichever button started it.
let reading: string | null = null
let voiceless = false
const listeners = new Set<() => void>()

function setReading(next: string | null) {
  reading = next
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** The id of what is being read, or null. */
export const useReading = () => useSyncExternalStore(subscribe, () => reading)

/** Whether the browser turned out to have no voice. */
export const useVoiceless = () => useSyncExternalStore(subscribe, () => voiceless)

/** Splits text at sentences, and long sentences at commas or spaces. */
export function pieces(text: string): string[] {
  const sentences = Array.from(new Intl.Segmenter('en', { granularity: 'sentence' }).segment(text), (s) =>
    s.segment.trim(),
  )
  return sentences.flatMap((sentence) => {
    const parts: string[] = []
    let rest = sentence
    while (rest.length > LONGEST) {
      const start = rest.slice(0, LONGEST)
      const at = Math.max(start.lastIndexOf(', ') + 1, start.lastIndexOf('; ') + 1) || start.lastIndexOf(' ')
      const end = at > 0 ? at : LONGEST
      parts.push(rest.slice(0, end))
      rest = rest.slice(end).trim()
    }
    return [...parts, rest].filter((part) => /[\p{L}\p{N}]/u.test(part))
  })
}

/** Stops the reading. With an id, only if that is what is being read. */
export function stopReading(id?: string): void {
  if (id && id !== reading) return
  setReading(null)
  window.speechSynthesis?.cancel()
}

export function read(id: string, text: string): void {
  stopReading()
  const queue = pieces(text)
  voiceless = false
  setReading(id)
  // Kept here because Chrome can discard an utterance before it ends, and then never says so.
  let current: SpeechSynthesisUtterance | undefined

  function next() {
    const piece = queue.shift()
    if (!piece) return setReading(null)
    const utterance = new SpeechSynthesisUtterance(piece)
    // A cancelled piece reports back late, when something else may be playing.
    utterance.onend = () => {
      if (current === utterance && reading === id) next()
    }
    utterance.onerror = () => {
      if (current !== utterance || reading !== id) return
      voiceless = true
      setReading(null)
    }
    current = utterance
    window.speechSynthesis.speak(utterance)
  }
  next()
}

// Some browsers keep talking after the page has gone.
window.addEventListener('pagehide', () => stopReading())

/** An answer without the marks that only matter on screen. */
export function spokenMarkdown(markdown: string): string {
  return markdown
    .replace(/^[ \t]*```[\s\S]*?(^[ \t]*```[ \t]*$|$(?![\s\S]))/gm, '')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^[ \t]*\|?[ \t:|-]+\|[ \t:|-]*$/gm, '')
    .replace(/^[ \t]*(?:#{1,6}|[-*+]|>)[ \t]+/gm, '')
    .replace(/\*\*|__|`/g, '')
    .replace(/(^|[\s(])[*_](\S(?:[^*_\n]*\S)?)[*_](?=[\s).,;:!?]|$)/gm, '$1$2')
    .replace(/^[ \t]*\||\|[ \t]*$/gm, '')
    .replace(/[ \t]*\|[ \t]*/g, ', ')
}

/** A page as flowing sentences: its lines end where the paper did, not where the sentence does. */
export const spokenPage = (text: string) =>
  text.replace(/(\p{Ll})-\n(?=\p{Ll})/gu, '$1').replace(/\n/g, ' ')
