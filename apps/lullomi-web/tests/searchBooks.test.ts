import { expect, it, vi } from 'vitest'
import { api, type Book, type S } from '../src/shared/http'
import { searchBooks } from '../src/features/library/searchBooks'

vi.mock('../src/shared/http', async (original) => ({
  ...(await original<typeof import('../src/shared/http')>()),
  api: vi.fn(),
}))
const books = Array.from(
  { length: 7 },
  (_, i) =>
    ({
      id: String(i),
      main_branch_id: 'main' + i,
      title: '书' + i,
    }) as Book,
)
const query: S['SearchRequest'] = {
  q: '白帆',
  category: 'text',
  cursor: 0,
  limit: 10,
  exact: false,
  include_drafts: true,
}
const empty: S['SearchResults'] = {
  counts: { text: 0, entity: 0, world: 0, asset: 0 },
  items: [],
  next_cursor: null,
}

it('中止跨书检索时不再启动下一批，迟到的响应不会被返回', async () => {
  const controller = new AbortController()
  // 在首批请求返回之前同步取消，模拟不遵守 signal 的迟到响应。
  const read = vi.mocked(api).mockReset().mockResolvedValue(empty)
  const search = searchBooks(books, query, controller.signal)
  expect(read).toHaveBeenCalledTimes(3)
  expect(read.mock.calls.every((call) => call[5] === controller.signal)).toBe(true)
  controller.abort()
  await expect(search).rejects.toMatchObject({ name: 'AbortError' })
  expect(read).toHaveBeenCalledTimes(3)
})

it('所有作品都查不到响应时保留错误，避免显示空结果', async () => {
  vi.mocked(api).mockReset().mockRejectedValue(new Error('检索暂时不可用'))
  await expect(searchBooks(books, query, new AbortController().signal)).rejects.toThrow(
    '检索暂时不可用',
  )
})

it('翻页只读取所需的作品，命中数变化后提示重新检索', async () => {
  const read = vi.mocked(api).mockReset().mockResolvedValue(empty)
  const signal = new AbortController().signal
  read.mockResolvedValueOnce({
    ...empty,
    counts: { ...empty.counts, text: 10 },
    items: Array(10).fill({ id: 'c' }),
  })
  read.mockResolvedValueOnce({
    ...empty,
    counts: { ...empty.counts, text: 1 },
    items: [{ id: 'd' }],
  })
  const first = await searchBooks(books, query, signal)
  expect(first.items).toHaveLength(10)
  expect(first.next_cursor).toBe(10)
  expect(read.mock.calls[3][2]).toMatchObject({ limit: 1 })
  read.mockClear()
  await expect(searchBooks(books, { ...query, cursor: 10 }, signal, first)).rejects.toThrow(
    '搜索结果已变化',
  )
  expect(read).toHaveBeenCalledTimes(1)
  expect(read.mock.calls[0][0]).toBe('/projects/1/branches/main1/search/results')
})
