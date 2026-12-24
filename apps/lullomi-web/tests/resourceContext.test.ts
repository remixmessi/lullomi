import { expect, it } from 'vitest'
import { resolveResourceBook } from '../src/features/library/resourceContext'

it('失效作品链接清空授权目标，不选择列表中的第一本书', () => {
  expect(resolveResourceBook('removed', ['first', 'second'], 'first', true)).toEqual({
    id: '',
    error: '链接中的作品已失效，未选择授权目标。',
  })
})

it('有效作品链接选择指定作品', () => {
  expect(resolveResourceBook('second', ['first', 'second'], 'first', true)).toEqual({
    id: 'second',
    error: '',
  })
})

it('移除作品参数后保留当前有效选择，否则使用列表首项', () => {
  expect(resolveResourceBook(undefined, ['first', 'second'], 'second', true).id).toBe('second')
  expect(resolveResourceBook(undefined, ['first', 'second'], 'removed', true).id).toBe('first')
})
