import { api, branch, type Book, type S } from '../../shared/http'

export type Hit = S['SearchHit'] & { source: Book }
type Query = S['SearchRequest']
type Results = S['SearchResults']
type Range = { source: Book; start: number; end: number }
export type SearchPage = Omit<Results, 'items'> & {
  items: Hit[]
  ranges: Range[]
  failed: number
}

// ranges 只描述同一次查询的书架顺序与命中区间。翻页时重新读取所需摘录。
export async function searchBooks(
  books: Book[],
  query: Query,
  signal: AbortSignal,
  previous?: SearchPage,
): Promise<SearchPage> {
  const { category, cursor, limit } = query
  const end = cursor + limit
  const items: Hit[] = []
  async function read(source: Book, start: number, size: number) {
    signal.throwIfAborted()
    const page = await api<Results>(
      branch(source) + '/search/results',
      'POST',
      { ...query, cursor: start, limit: size },
      undefined,
      undefined,
      signal,
    )
    return { source, page }
  }

  if (previous) {
    for (const range of previous.ranges) {
      if (range.start >= end) break
      if (range.end <= cursor) continue
      const start = Math.max(cursor, range.start)
      const { source, page } = await read(
        range.source,
        start - range.start,
        Math.min(end, range.end) - start,
      )
      if (page.counts[category] !== range.end - range.start)
        throw Error('搜索结果已变化，请重新搜索。')
      items.push(...page.items.map((hit) => ({ ...hit, source })))
    }
    return { ...previous, items, next_cursor: end < previous.counts[category] ? end : null }
  }

  const counts = { text: 0, entity: 0, world: 0, asset: 0 }
  const ranges: Range[] = []
  let failed = 0
  let failure: unknown
  // 限制并发与在途摘录数，按作品列表顺序合并，首屏凑齐后只取接口允许的最小条数。
  const batchSize = 3
  for (let i = 0; i < books.length; i += batchSize) {
    const size = Math.max(1, limit - items.length)
    const batch = await Promise.allSettled(
      books.slice(i, i + batchSize).map((book) => read(book, 0, size)),
    )
    signal.throwIfAborted()
    for (const response of batch) {
      if (response.status === 'rejected') {
        failed++
        failure = response.reason
        continue
      }
      const { source, page } = response.value
      const start = counts[category]
      for (const key of Object.keys(counts) as Query['category'][]) counts[key] += page.counts[key]
      if (counts[category] > start) ranges.push({ source, start, end: counts[category] })
      items.push(...page.items.slice(0, limit - items.length).map((hit) => ({ ...hit, source })))
    }
  }
  if (failed && failed === books.length) throw failure
  return { counts, items, ranges, failed, next_cursor: counts[category] > end ? end : null }
}
