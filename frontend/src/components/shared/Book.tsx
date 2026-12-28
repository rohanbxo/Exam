const TINTS = 5

/** Each document keeps one colour everywhere it appears. */
export function tint(documents: string[], name: string): string {
  const index = documents.indexOf(name)
  return index < 0 ? '' : `tint-${index % TINTS}`
}

export default function Book({ name, className }: { name: string; className: string }) {
  const type = /\.(pdf|docx|pptx|txt|md|png|jpe?g|webp)$/i.exec(name)?.[1] ?? 'web'
  return (
    <span className={`book ${className}`} aria-hidden="true">
      <i>{type.toLowerCase()}</i>
    </span>
  )
}
