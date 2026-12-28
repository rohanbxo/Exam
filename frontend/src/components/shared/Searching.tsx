/** Lines of text with a highlighter running over them. */
export default function Searching({ label }: { label: string }) {
  return (
    <div className="searching" role="status">
      <p className="quiet">{label}</p>
      <i />
      <i />
      <i />
    </div>
  )
}
