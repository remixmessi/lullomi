import type { Row } from './document'
export type Hit = { from: number; to: number; index: number; before: string; after: string }
// ProseMirror positions count UTF-16 code units and paragraph boundaries.
export function findRanges(rows: Row[], needle: string) {
  const hits: Hit[] = []
  if (!needle) return hits
  let start = 1
  for (const [index, { text }] of rows.entries()) {
    let offset = 0
    while ((offset = text.indexOf(needle, offset)) >= 0) {
      const end = offset + needle.length
      hits.push({
        from: start + offset,
        to: start + end,
        index,
        before: Array.from(text.slice(Math.max(0, offset - 28), offset))
          .slice(-12)
          .join(''),
        after: Array.from(text.slice(end, end + 28))
          .slice(0, 12)
          .join(''),
      })
      offset = end
    }
    start += text.length + 2
  }
  return hits
}
// The server checks protected offsets in Unicode code points within each paragraph.
export function protectedChange(
  before: Row[],
  after: Row[],
  locks: { paragraph_id: string; range_start: number; range_end: number }[],
) {
  const old = new Map(before.map((r) => [r.id, r.text])),
    next = new Map(after.map((r) => [r.id, r.text]))
  return locks.some(({ paragraph_id: id, range_start: start, range_end: end }) => {
    const original = old.get(id),
      changed = next.get(id)
    if (original === undefined || changed === undefined) return true
    return Array.from(original).slice(start, end).join('') !== Array.from(changed).slice(start, end).join('')
  })
}
