import { useEffect, useId, useState } from 'react'
import { repair, steps } from './mermaidText.ts'

/** Draws Mermaid source. Loaded with the first diagram, because the library is large. */
async function draw(id: string, source: string): Promise<string> {
  const { default: mermaid } = await import('mermaid')
  mermaid.initialize({ theme: 'base', securityLevel: 'strict' })
  try {
    return (await mermaid.render(id, source)).svg
  } catch {
    return (await mermaid.render(id, repair(source))).svg
  }
}

/** A diagram from an answer. One that can't be drawn is written out as its steps. */
export default function Diagram({ source }: { source: string }) {
  const id = `diagram${useId().replace(/\W/g, '')}`
  const [svg, setSvg] = useState('')
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let current = true
    draw(id, source).then(
      (drawn) => {
        if (current) setSvg(drawn)
      },
      () => {
        if (current) setFailed(true)
      },
    )
    return () => {
      current = false
    }
  }, [id, source])

  if (failed) {
    const lines = steps(source)
    return (
      <>
        <p className="quiet">This diagram couldn’t be drawn, so here it is as text.</p>
        {lines.length > 0 ? (
          <ul>
            {lines.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        ) : (
          <pre>{source}</pre>
        )}
      </>
    )
  }
  if (!svg) return <p className="quiet">Drawing a diagram…</p>
  // Mermaid's strict mode escapes any HTML in the labels.
  // eslint-disable-next-line react/no-danger
  return <div className="diagram" dangerouslySetInnerHTML={{ __html: svg }} />
}
