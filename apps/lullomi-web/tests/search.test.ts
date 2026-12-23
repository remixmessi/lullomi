import { expect, it } from 'vitest'
import { searchRange, passSearch, takeSearch } from '../src/features/writing/search'
const rows = [
  { id: '1', text: '🌊第一段' },
  { id: '2', text: '🌊灯塔' },
]
const anchor = { chapter_id: 'a', revision_id: 'r', paragraph_id: '2', start: 1, end: 3 }
it('把搜索范围从 Unicode 码点转换为编辑器位置，越界和跨版本不定位', () => {
  expect(searchRange(rows, 'r', anchor)).toEqual({ from: 10, to: 12 })
  expect(searchRange(rows, 'old', anchor)).toBeUndefined()
  expect(searchRange(rows, 'r', { ...anchor, end: 4 })).toBeUndefined()
  expect(searchRange(rows, 'r', { ...anchor, paragraph_id: 'gone' })).toBeUndefined()
})
it('查找跳转只允许原账号和目标章节消费一次', () => {
  const target = { owner: 'u', book: 'b', chapter: 'a' }
  const id = passSearch(target, 'locate', anchor)
  expect(takeSearch(id, { ...target, owner: 'v' })).toBeUndefined()
  const second = passSearch(target, 'locate', anchor)
  expect(takeSearch(second, { ...target, chapter: 'c' })).toBeUndefined()
  const third = passSearch(target, 'locate', anchor)
  expect(takeSearch(third, target)?.anchor).toEqual(anchor)
  expect(takeSearch(third, target)).toBeUndefined()
})
