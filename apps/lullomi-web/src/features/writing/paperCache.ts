import type { Chapter, Draft } from '../../shared/http'
import {
  copies,
  matchingCopy,
  offlineOwner,
  papers,
  type Copy,
  type PaperCache,
} from '../../shared/session'

type Directory = Pick<PaperCache, 'chapters' | 'volumes'> & { orderVersion: number }

// 草稿以 ChapterHead 版本为准。批量同步时保留正在编辑的章，仍只缓存五章正文。
function remember(cache: PaperCache, draft: Draft, pin?: string) {
  if (!cache.chapters.some((c) => c.id === draft.chapter_id)) return
  const current = cache.drafts.find((d) => d.chapter_id === draft.chapter_id)
  if (current && current.lock_version > draft.lock_version) return
  const rest = cache.drafts.filter((d) => d.chapter_id !== draft.chapter_id)
  const pinned = rest.find((d) => d.chapter_id === pin)
  cache.drafts = [draft, ...(pinned ? [pinned] : []), ...rest.filter((d) => d !== pinned)].slice(
    0,
    5,
  )
}

// 目录只接受更新的完整快照。旧页面保存正文时不回写其打开时的目录。
export function cacheDraft(
  key: string,
  base: string,
  draft: Draft,
  directory: Directory,
  prepared?: PaperCache,
) {
  return papers.db.transaction('rw', papers, async () => {
    const stored = await papers.get(key)
    const cache = stored?.base === base ? stored : prepared
    if (!cache || (!prepared && offlineOwner() !== cache.owner)) return
    if (prepared) {
      cache.worlds = prepared.worlds
      cache.people = prepared.people
      cache.title = prepared.title
    }
    // 仅作者明确准备离线资料时允许同版本大纲刷新。旧标签保存正文不会回写大纲。
    if (directory.orderVersion > (cache.orderVersion ?? -1)) {
      const localIds = new Map(cache.chapters.map((c) => [c.id, c.client_chapter_id]))
      cache.chapters = directory.chapters.map((c) => ({
        ...c,
        client_chapter_id: c.client_chapter_id ?? localIds.get(c.id),
      }))
      cache.volumes = directory.volumes
      cache.orderVersion = directory.orderVersion
      cache.outlines = prepared?.outlines ?? cache.outlines
      cache.drafts = cache.drafts.filter((d) => cache.chapters.some((c) => c.id === d.chapter_id))
    }
    if (prepared && directory.orderVersion === (cache.orderVersion ?? -1))
      cache.outlines = prepared.outlines
    remember(cache, draft)
    await papers.put(JSON.parse(JSON.stringify(cache)))
  })
}

// 落盘服务器回执与移除本机稿共用事务。中断、空间不足或另一标签改稿时仍保留副本。
type Receipt = {
  created?: Chapter
  pin?: string
  revision?: Pick<Copy, 'path' | 'etag' | 'paragraphs' | 'request'>
}
export function acceptDraft(data: PaperCache, copy: Copy, draft: Draft, receipt: Receipt = {}) {
  const { created, pin, revision } = receipt
  return papers.db.transaction('rw', papers, copies, async () => {
    const cache = await papers.get(data.key)
    if (
      !cache ||
      cache.base !== data.base ||
      cache.owner !== data.owner ||
      offlineOwner() !== data.owner
    )
      throw Error('离线资料已变化，请重新准备。')
    const matching = matchingCopy(copy)
    const changed = revision
      ? await matching.modify({ ...revision, newChapter: undefined })
      : await matching.delete()
    if (!changed) return false
    if (created) {
      const existing = cache.chapters.find((c) => c.id === created.id)
      if (!existing) cache.chapters.push(created)
      else existing.client_chapter_id ??= created.client_chapter_id
    }
    if (!cache.chapters.some((c) => c.id === draft.chapter_id))
      throw Error('目录已变化，请先下载本机稿并重新准备。')
    remember(cache, draft, pin)
    await papers.put(JSON.parse(JSON.stringify(cache)))
    return true
  })
}
