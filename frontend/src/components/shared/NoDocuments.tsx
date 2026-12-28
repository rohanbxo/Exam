import Papers from './Papers.tsx'

export default function NoDocuments({ onAdd }: { onAdd: () => void }) {
  return (
    <div className="open-book">
      <div className="text">
        <h1>Add something to study first</h1>
        <p>Inkling answers and summarizes from the documents and web pages you give it.</p>
        <button type="button" className="button" onClick={onAdd}>
          Add documents
        </button>
      </div>
      <aside>
        <Papers />
      </aside>
    </div>
  )
}
