import type { Copy, PaperCache } from '../../shared/session'

export function offlineCopyLocation(
  cache: Pick<PaperCache, 'book'>,
  copy: Pick<Copy, 'key' | 'path' | 'newChapter'>,
) {
  const chapter = copy.newChapter?.id || copy.path.split('/').at(-1)
  if (!chapter) throw new Error('本机副本缺少章节定位。')
  return {
    path: '/book/' + cache.book + '/write/' + chapter,
    query: { copy: copy.key },
  }
}
