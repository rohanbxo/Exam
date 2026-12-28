import Book, { tint } from './Book.tsx'

export default function BookList({ names, documents }: { names: string[]; documents: string[] }) {
  return (
    <ul className="names">
      {names.map((name) => (
        <li key={name}>
          <Book name={name} className={tint(documents, name)} />
          {name}
        </li>
      ))}
    </ul>
  )
}
