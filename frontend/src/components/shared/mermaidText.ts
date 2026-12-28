/** Quotes labels and renames `end`, the two slips language models make most in flowcharts. */
export function repair(source: string): string {
  const quoted = (text: string) => `"${text.trim().replace(/"/g, "'")}"`
  // A label runs to the last bracket before an arrow or the end of the line.
  const after = String.raw`(?=\s*(?:$|;|&|:::|<?[-=~.]{2}))`
  return source
    .replace(new RegExp(String.raw`(\w)\[(?!["[(/\\])(.+?)\]${after}`, 'gm'), (_, id, text) => `${id}[${quoted(text)}]`)
    .replace(new RegExp(String.raw`(\w)\{(?!["{])(.+?)\}${after}`, 'gm'), (_, id, text) => `${id}{${quoted(text)}}`)
    .replace(new RegExp(String.raw`(\w)\((?!["([])(.+?)\)${after}`, 'gm'), (_, id, text) => `${id}(${quoted(text)})`)
    .replace(/\|(?!")([^|\n]+)\|/g, (_, text) => `|${quoted(text)}|`)
    .split('\n')
    // On a line of its own, `end` closes a subgraph.
    .map((line) =>
      line.trim() === 'end'
        ? line
        : line
            .replace(/(^\s*|[>|&]\s*)end(?=[[({])/g, '$1end_')
            .replace(/(^\s*|[>|&]\s*)end(?=\s*(?:[;&]|$|[-=]{2}))/g, '$1end_["end"]'),
    )
    .join('\n')
}

const NOT_A_STEP =
  /^(flowchart|graph|sequenceDiagram|stateDiagram|erDiagram|participant|actor|subgraph|end$|class|classDef|style|linkStyle|direction|%%)/

const ARROW = /\s*(?:<?(?:-{1,3}|={2,3}|-\.+-?)>{1,2})[+-]?\s*/
const NODE = /(\w+)[[({]+(?:"([^"\n]*)"|([^"\n]*?))[\])}]+(?=\s|;|:::|$)/g

/** The arrows of a diagram as sentences, such as "Client → Server: SYN". */
export function steps(source: string): string[] {
  const isFlowchart = /^\s*(flowchart|graph)\b/.test(source)
  const text = isFlowchart ? repair(source) : source
  const names = new Map<string, string>()
  const named = [
    ...text.matchAll(NODE),
    ...text.matchAll(/^\s*(?:participant|actor)\s+(\w+)\s+as\s+(.+)$/gm),
  ]
  for (const [, id = '', quoted, bare] of named) names.set(id, quoted ?? bare ?? id)

  // The second pattern is a label that was cut off before its closing quote.
  const name = (part: string) => names.get(/^\w+/.exec(part)?.[0] ?? '') ?? part.replace(/^\w+[[({]+"?/, '')

  return text
    .split(isFlowchart ? /[\n;]/ : '\n')
    .map((line) => line.trim())
    .filter((line) => !NOT_A_STEP.test(line))
    .flatMap((line) => {
      const labels: string[] = []
      const keep = (_: string, label: string) => {
        labels.push(label.trim())
        return ''
      }
      const arrows = isFlowchart
        ? line.replace(/\|"?([^|]*?)"?\|/g, keep).replace(/(?<=\s--)\s+([^->][^->]*?)\s+--(?=>)/g, keep)
        : line.replace(/:\s*(.*)$/, keep)
      const places = arrows.split(ARROW).map((part) => name(part.trim()))
      if (places.length < 2) return []
      return [places.join(' → ') + (labels.length ? `: ${labels.join(', ')}` : '')]
    })
}
