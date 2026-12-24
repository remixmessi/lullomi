import { expect, test } from 'vitest'
import { differences } from '../src/features/ai/agentManagement'
test('比较两版时保留资料缺省和显式清空的区别', () => {
  expect(
    differences(
      { 提示词: '甲', 资料: '全部', 技能: 'v1' },
      { 提示词: '甲', 资料: '无', 技能: 'v2' },
    ),
  ).toEqual([
    ['资料', '全部', '无'],
    ['技能', 'v1', 'v2'],
  ])
})
