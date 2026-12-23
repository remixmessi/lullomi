import { expect, it } from 'vitest'
import { canRequest, defaultValue, keys } from '../src/features/ai/automatic'
import { readWorkflow } from '../src/features/ai/packages'
import type { S } from '../src/shared/http'
it('自动辅助遵守作品授权、模型选择和每项开关', () => {
  const book = {
    external_allowed: true,
    auto_trigger: {
      model_profile_id: 'local',
      effective: { inline: true, plot: false, character: true, foreshadow: false, review: 'workflow' },
    },
  } as S['BookSettings']
  expect(canRequest(book, 'idle')).toBe(true)
  expect(canRequest(book, 'paragraph')).toBe(true)
  expect(canRequest(book, 'chapter')).toBe(false)
  expect(canRequest(book, 'before_final')).toBe(false)
  book.auto_trigger.effective.review = true
  expect(canRequest(book, 'before_final')).toBe(true)
  book.external_allowed = false
  expect(canRequest(book, 'before_final')).toBe(false)
  book.external_allowed = true
  book.auto_trigger.model_profile_id = null
  expect(canRequest(book, 'idle')).toBe(false)
})
it('平衡预设只在工作流审稿，保守和智能预设分别默认关闭和开启', () => {
  for (const key of keys) {
    expect(defaultValue('conservative', key)).toBe(false)
    expect(defaultValue('smart', key)).toBe(true)
  }
  expect(defaultValue('balanced', 'review')).toBe('workflow')
  expect(defaultValue('balanced', 'inline')).toBe(false)
  expect(defaultValue('balanced', 'extraction')).toBe(true)
})
it('分享包保留检查范围与确认输入，拒绝私有配置和未知节点', () => {
  const node = { id: 'writer', type: 'write_candidate' }
  const parse = (first: object) =>
    readWorkflow(
      JSON.stringify({
        title: '一章',
        definition: {
          nodes: [
            first,
            { id: 'review', type: 'review' },
            {
              id: 'r',
              type: 'revise',
              rounds: 1,
              inputs: { candidate: 'writer', arg1: 'review' },
              revision_checks: ['剧情逻辑'],
            },
            { id: 'ok', type: 'author_confirm', inputs: { text: 'r' } },
          ],
          edges: [
            ['writer', 'review'],
            ['writer', 'r'],
            ['review', 'r'],
            ['r', 'ok'],
          ],
        },
      }),
    )
  expect(parse(node).definition.nodes).toMatchObject([
    node,
    { type: 'review' },
    { revision_checks: ['剧情逻辑'] },
    { inputs: { text: 'r' } },
  ])
  for (const extra of [
    { prompt: '不公开' },
    { model_profile_id: 'local' },
    { type: 'external' },
    { bindings: ['bad'] },
  ])
    expect(() => parse({ ...node, ...extra })).toThrow(/私人配置/)
})
