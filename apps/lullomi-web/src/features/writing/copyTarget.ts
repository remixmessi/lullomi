import type { Copy, PaperCache } from '../../shared/session'

export function copyChapter(copy: Copy, owner: string, base: string) {
  const prefix = base + '/chapters/'
  if (copy.owner !== owner || !copy.path.startsWith(prefix)) return
  const id = copy.path.slice(prefix.length)
  if (!id || id.includes('/') || (copy.newChapter && copy.newChapter.id !== id)) return
  return id
}

export function offlineTarget(cache: PaperCache, rows: Copy[], chapter: string, key?: string) {
  const eligible = rows.filter(row => {
    const id = copyChapter(row, cache.owner, cache.base)
    return id && (row.newChapter || cache.chapters.some(item => item.id === id)) && (!chapter || chapter === id)
  })
  if (key !== undefined) return eligible.find(row => row.key === key)?.key
  return eligible[0]?.key ?? cache.drafts.find(row => (!chapter || row.chapter_id === chapter)
    && cache.chapters.some(item => item.id === row.chapter_id))?.chapter_id
}
