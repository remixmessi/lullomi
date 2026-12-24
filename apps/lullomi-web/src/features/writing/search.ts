import { shallowRef } from 'vue'
import type { S } from '../../shared/http'
import type { Row } from './document'

type Target = { owner: string; book: string; chapter: string }
type Anchor = S['ReferencePassage'] & { start: number; end: number }
type Jump = { target: Target; action: 'locate' | 'cite'; anchor: Anchor; id: string }
// 只在同一次应用导航内使用，正文、查询词和引用内容不进入历史记录。
export const pendingQuery = shallowRef<{ owner: string; keyword: string }>()
let pending: Jump | undefined
export function passSearch(target: Target, action: Jump['action'], anchor: Anchor) {
  const id = crypto.randomUUID()
  pending = { target, action, anchor, id }
  return id
}
export function takeSearch(id: unknown, target: Target) {
  const value = pending
  pending = undefined
  if (!value || value.id !== id) return
  const t = value.target
  if (t.owner === target.owner && t.book === target.book && t.chapter === target.chapter)
    return value
}
export function searchRange(rows: Row[], revision: string, anchor: Anchor) {
  if (revision !== anchor.revision_id) return
  let pos = 1
  for (const row of rows) {
    if (row.id === anchor.paragraph_id) {
      const chars = Array.from(row.text)
      if (anchor.start < 0 || anchor.end <= anchor.start || anchor.end > chars.length) return
      return {
        from: pos + chars.slice(0, anchor.start).join('').length,
        to: pos + chars.slice(0, anchor.end).join('').length,
      }
    }
    pos += row.text.length + 2
  }
}
