import { expect, it } from 'vitest'
import { chapterProgress, quoteParts, noteTags, storySequence } from '../src/features/library/study'

const chapters = [
  { chapter_key: 'a', title: '夜航', ordinal: 1 },
  { chapter_key: 'c', title: '夜航', ordinal: 3 },
]
const part = (chapter_key: string, part_no: number, status: string) => ({
  chapter_key,
  part_no,
  status,
})
it('按选章顺序合并同名章中的多个分片，不把未选章计入进度', () => {
  const rows = chapterProgress(chapters, [
    part('c', 2, 'failed'),
    part('a', 1, 'completed'),
    part('b', 1, 'completed'),
    part('c', 1, 'completed'),
  ])
  expect(rows.map((r) => [r.ordinal, r.total, r.done, r.status])).toEqual([
    [1, 1, 1, 'completed'],
    [3, 2, 1, 'failed'],
  ])
})
it('保留结果不明状态，空片段不表示完成', () => {
  const rows = chapterProgress(chapters, [part('c', 1, 'uncertain'), part('c', 2, 'queued')])
  expect(rows.map((r) => r.status)).toEqual(['unknown', 'uncertain'])
})
it('对读按码点定位重复引文，位置或原句不符时不展示错位的原文', () => {
  const quote = { text: '灯。🌊灯。', range_start: 3, range_end: 5, quote: '灯。' }
  expect(quoteParts(quote)).toEqual(['灯。🌊', '灯。', ''])
  expect(quoteParts({ ...quote, range_start: 2 })).toBeUndefined()
  expect(quoteParts({ ...quote, range_end: 6 })).toBeUndefined()
})
it('中文与英文分隔符混用时去重标签，保留作者顺序', () => {
  expect(noteTags(' 叙事、 叙事，景物, 节奏、 ')).toEqual(['叙事', '景物', '节奏'])
})

it('情节按原章序排列，保留未选区间和无引文的空位，跳转仍使用原条目位置', () => {
  const items = [
    { evidence_chapters: ['c'], claim: '结尾' },
    { evidence_chapters: [], claim: '无依据' },
    { evidence_chapters: ['a'], claim: '开头' },
    { evidence_chapters: ['a'], claim: '入港' },
  ]
  const result = storySequence(
    [...chapters, { chapter_key: 'd', ordinal: 6, title: '夜航' }],
    items,
  )
  expect(result.map((x) => x.label)).toEqual([
    '第 1 章 · 开头',
    '第 1 章 · 入港',
    '第 2 章未选',
    '第 3 章 · 结尾',
    '第 4～5 章未选',
    '第 6 章暂无可定位的结论',
  ])
  expect(result.map((x) => x.position)).toEqual([2, 3, undefined, 0, undefined, undefined])
})
