import { it, expect } from 'vitest'
import { retrySummary, outputText } from '../src/features/ai/retry'
const nodes = [
  { id: 'writer', type: 'write_candidate' },
  { id: 'continuity', type: 'review', prompt: '明鉴。核对记忆' },
  { id: 'style', type: 'review', prompt: '清辞。核对文风' },
]
const rows = [
  { generation: 1, node_path: 'flow/style', status: 'failed' },
  { generation: 2, node_path: 'flow/continuity', status: 'failed' },
  { generation: 2, node_path: 'write', status: 'failed' },
]
const task = { generation: 2, outputs: { writer: '海上', style: '[]' } }
it('只在当前执行仅剩一项预置审稿时指明单项重试', () => {
  expect(retrySummary(task, rows, nodes).single).toBe('明鉴')
  expect(
    retrySummary(task, rows, [...nodes, { id: 'revise', type: 'revise' }]).single,
  ).toBeUndefined()
  expect(
    retrySummary(
      task,
      rows,
      nodes.map((n) => ({ ...n, prompt: '自定义' })),
    ).single,
  ).toBeUndefined()
  const both = retrySummary(
    { ...task, outputs: { writer: '海上' } },
    [...rows, { ...rows[0], generation: 2 }],
    nodes,
  )
  expect(both.single).toBeUndefined()
  expect(both.failed).toEqual(['明鉴', '清辞'])
})
it('审核意见按稿次呈现，普通正文和非标准结果保留原文', () => {
  expect(outputText('[]', true)).toBe('未提出修改意见')
  expect(outputText('[{"candidate_index":1,"comment":"保留灯火"}]', true)).toContain('第 2 稿')
  expect(outputText('[{"title":"原文"}]', true)).toBe('[{"title":"原文"}]')
  expect(outputText(['甲', '乙'], false)).toContain('乙')
  expect(outputText('[]', false)).toBe('[]')
})
