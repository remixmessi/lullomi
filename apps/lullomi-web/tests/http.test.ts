import { afterEach, expect, it, vi } from 'vitest'
import { api, credentials } from '../src/shared/http'

afterEach(() => {
  credentials()
  vi.unstubAllGlobals()
})

it('名称或邮箱重复提示只用于注册，策划冲突保留服务端的说明', async () => {
  credentials('test')
  vi.stubGlobal('fetch', async () =>
    Response.json({ code: 'conflict', message: '记录冲突' }, { status: 409 }),
  )
  await expect(api('/me/book-discussions', 'POST', {})).rejects.toThrow('记录冲突')
  await expect(api('/auth/register', 'POST', {})).rejects.toThrow('名称或邮箱')
})
