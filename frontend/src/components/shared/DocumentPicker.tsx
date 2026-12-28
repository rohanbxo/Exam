import Book, { tint } from './Book.tsx'

/** Which documents to use. `undefined` means all of them, including ones added later. */
export type Chosen = string[] | undefined

export interface DocumentChoice {
  documents: string[]
  chosen: Chosen
  onChoose: (chosen: Chosen) => void
}

export const chosenFrom = (documents: string[], chosen: Chosen) =>
  chosen ? documents.filter((name) => chosen.includes(name)) : documents

export default function DocumentPicker({ documents, chosen, onChoose }: DocumentChoice) {
  const selected = chosenFrom(documents, chosen)
  const all = selected.length === documents.length

  function toggle(name: string) {
    const next = documents.filter((d) => (d === name) !== selected.includes(d))
    onChoose(next.length === documents.length ? undefined : next)
  }

  return (
    <fieldset className="picker">
      <legend>Use these documents</legend>
      <button type="button" className="link" onClick={() => onChoose(all ? [] : undefined)}>
        {all ? 'Untick all' : 'Tick all'}
      </button>
      <ul>
        {documents.map((name) => (
          <li key={name}>
            <label>
              <input type="checkbox" checked={selected.includes(name)} onChange={() => toggle(name)} />
              <Book name={name} className={tint(documents, name)} />
              <span>{name}</span>
            </label>
          </li>
        ))}
      </ul>
    </fieldset>
  )
}
