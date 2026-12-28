// Shorter lines, such as "Fig. 2", are likely to match in the wrong place.
const SHORT_LINE = 8

/** Letters and digits only, because spaces, hyphens and ligatures differ between readers. */
const plain = (text: string) => text.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')

/** Where a passage appears in an element: as one piece, or line by line if the order differs. */
export function findPassage(root: Node, passage: string): Range[] {
  let text = ''
  const places: { node: Text; start: number; end: number }[] = []
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  while (walker.nextNode()) {
    const node = walker.currentNode as Text
    let start = 0
    for (const character of node.data) {
      const end = start + character.length
      for (const letter of plain(character)) {
        text += letter
        for (let i = 0; i < letter.length; i++) places.push({ node, start, end })
      }
      start = end
    }
  }

  function find(wanted: string, from = 0): [number, Range] | null {
    const at = text.indexOf(wanted, from)
    const first = places[at]
    const last = places[at + wanted.length - 1]
    if (!wanted || !first || !last) return null
    const range = document.createRange()
    range.setStart(first.node, first.start)
    range.setEnd(last.node, last.end)
    return [at + wanted.length, range]
  }

  const whole = find(plain(passage))
  if (whole) return [whole[1]]

  const ranges: Range[] = []
  let position = 0
  for (const line of passage.split('\n').map(plain)) {
    if (line.length < SHORT_LINE) continue
    const found = find(line, position) ?? find(line)
    if (found) {
      position = found[0]
      ranges.push(found[1])
    }
  }
  return ranges
}

/** Highlights ranges without changing the page. Styled by ::highlight(passage). */
export function showHighlight(ranges: Range[]): void {
  // Older browsers can't do this. They still open the right page.
  if ('highlights' in CSS) CSS.highlights.set('passage', new Highlight(...ranges))
}

/** Scrolls so that a range sits in the upper part of its scrolling container. */
export function scrollToRange(container: HTMLElement, range: Range): void {
  const offset = range.getBoundingClientRect().top - container.getBoundingClientRect().top
  container.scrollTop += offset - container.clientHeight / 4
}
