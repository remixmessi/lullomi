import { expect, it } from 'vitest'
import { checkpoint, restore, type Plan } from '../src/features/books/planning'
const guide = {
  step: 2,
  fields: { 主角与目标: '  寻找旧友  ', 一句话灵感: '海风', 人物关系: ' ' },
  locked: ['主角与目标', '人物关系'],
}
const item: Plan = {
  id: 'one',
  mode: 'wizard',
  proposal: { guide },
  status: 'pending',
  locked: false,
  lock_version: 1,
  outline_id: null,
}
it('按引导顺序仅保存非空字段，锁定不丢失', () => {
  const data = checkpoint(guide)
  expect(Object.keys(data.fields)).toEqual(['一句话灵感', '主角与目标'])
  expect(data.locked).toEqual(['主角与目标'])
  expect(data.fields['主角与目标']).toBe('寻找旧友')
})
it('继续引导跳过已撤回、旧格式和无法识别的记录', () => {
  const old = { ...item, proposal: { body: '早期手记' } }
  const other = {
    ...item,
    proposal: { guide: { step: 0, locked: [], fields: { 已废弃字段: '其他' } } },
  }
  expect(restore([{ ...item, status: 'skipped' }, old])).toEqual({
    step: 0,
    fields: {},
    locked: [],
  })
  expect(restore([other, old, item])).toEqual(checkpoint(guide))
})
it('最新引导记录清空全部字段后不会恢复较早内容', () => {
  const cleared = {
    ...item,
    id: 'cleared',
    proposal: { guide: { step: 2, fields: {}, locked: [] } },
  }
  expect(restore([cleared, item])).toEqual({ step: 2, fields: {}, locked: [] })
})
