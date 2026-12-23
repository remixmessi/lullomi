import { test, expect, type Page } from '@playwright/test'
import { start, source, original, button } from './fixture'

async function loseFirstReceipt(page: Page, url: string, status: number) {
  const requests: { key: string; body: string | null }[] = []
  await page.route(url, async (route) => {
    const request = route.request()
    if (request.method() !== 'POST') return route.continue()
    requests.push({ key: request.headers()['idempotency-key'], body: request.postData() })
    const response = await route.fetch()
    expect(response.status()).toBe(status)
    if (requests.length === 1) return route.abort('failed')
    await route.fulfill({ response })
  })
  return requests
}

test('建章回执丢失后同一弹窗重试只创建一章', async ({ page: p }) => {
  await start(p)
  await original(p)
  const requests = await loseFirstReceipt(p, '**/chapters', 201)
  await p.getByTitle('新建章节').click()
  await p.getByLabel('章节标题', { exact: true }).fill('归舟')
  await button(p, '创建').click()
  await expect(button(p, '创建')).toBeEnabled()
  await button(p, '创建').click()
  await expect(p.getByRole('heading', { name: '归舟' })).toBeVisible()
  expect(requests).toHaveLength(2)
  expect(requests[1]).toEqual(requests[0])
  expect(requests[0].key).toBeTruthy()
  await p.reload()
  await expect(p.locator('.leftPane').getByText('归舟', { exact: true })).toHaveCount(1)
})

test('导入回执丢失后禁止清理，原请求核对只导入一次', async ({ page: p }) => {
  await start(p)
  await p.goto('/import')
  await p.locator('input[type=file]').setInputFiles(source)
  await button(p, '预览分章').click()
  await button(p, '确认章节边界').click()
  const requests = await loseFirstReceipt(p, '**/imports/*/commit', 200)
  const deletes: string[] = []
  p.on('request', (r) => {
    if (r.method() === 'DELETE') deletes.push(r.url())
  })
  await button(p, '确认导入').click()
  await expect(p.getByRole('alert')).toBeVisible()
  await expect(button(p, '取消导入')).toBeDisabled()
  await expect(button(p, '上一步')).toBeDisabled()
  await button(p, '核对导入结果').click()
  await expect(p.locator('.tiptap')).toHaveText('白帆靠岸。')
  expect(deletes).toEqual([])
  expect(requests).toHaveLength(2)
  expect(requests[1]).toEqual(requests[0])
  await expect(p.locator('.leftPane').getByText('第二章 靠岸', { exact: true })).toHaveCount(1)
})

test('追加导入仅列出将定稿的新章，修订仍为草稿', async ({ page: p }) => {
  await start(p)
  await original(p)
  await p.getByText('作品概览与资料').click()
  await p.getByText('追加旧稿').click()
  await p
    .locator('input[type=file]')
    .setInputFiles({ ...source, buffer: Buffer.from('第一章 远航\n新正文\n第三章 回望\n看海。') })
  await button(p, '预览分章').click()
  await button(p, '确认章节边界').click()
  await p.getByLabel('第 1 章处理方式').selectOption('revision')
  await expect(p.getByText('新正文', { exact: true })).toBeVisible()
  await p.getByLabel('从新增章节中定稿前几章？').fill('1')
  await expect(p.getByText('将定稿的新增章节为第三章 回望。')).toBeVisible()
  await button(p, '确认导入').click()
  await expect(p.locator('.tiptap')).toHaveText('看海。')
  await expect(p.getByText('已定稿', { exact: true })).toBeVisible()
  await p.locator('.leftPane').getByText('第一章 远航', { exact: true }).click()
  await expect(p.locator('.tiptap')).toHaveText('新正文')
  await expect(p.getByText('修订稿', { exact: true })).toBeVisible()
})

test('取消未提交的预览可同时回收空书，重新预览会先释放旧附件', async ({ page: p }) => {
  await start(p)
  await p.goto('/import')
  await p.locator('input[type=file]').setInputFiles(source)
  const deletes: string[] = []
  p.on('request', (r) => {
    if (r.method() === 'DELETE') deletes.push(r.url())
  })
  await button(p, '预览分章').click()
  await button(p, '上一步').click()
  await button(p, '预览分章').click()
  await expect(button(p, '确认章节边界')).toBeVisible()
  expect(deletes).toHaveLength(1)
  p.once('dialog', (d) => d.accept())
  await button(p, '取消导入').click()
  await expect(p.getByText('从一本书开始')).toBeVisible()
  expect(deletes).toHaveLength(2)
  expect(deletes[1]).toContain('discard_empty=true')
})

for (const status of [403, 408, 429])
  test('建章丢回执后遇 ' + status + ' 仍复用原请求', async ({ page: p }) => {
    await start(p)
    await original(p)
    const requests: { body: string | null; key: string }[] = []
    await p.route('**/chapters', async (route) => {
      const req = route.request()
      if (req.method() !== 'POST') return route.continue()
      requests.push({ body: req.postData(), key: req.headers()['idempotency-key'] })
      if (requests.length === 2)
        return route.fulfill({ status, json: { code: 'retry', message: '稍后重试' } })
      const response = await route.fetch()
      expect(response.status()).toBe(201)
      if (requests.length === 1) return route.abort('failed')
      await route.fulfill({ response })
    })
    await p.getByTitle('新建章节').click()
    await p.getByLabel('章节标题', { exact: true }).fill('归舟')
    await button(p, '创建').click()
    await expect(button(p, '创建')).toBeEnabled()
    await button(p, '创建').click()
    await expect(p.getByText('稍后重试')).toBeVisible()
    if (status === 429) {
      await button(p, '关闭').click()
      await p.getByTitle('新建章节').click()
    }
    const field = p.getByLabel('章节标题', { exact: true })
    await expect(field).toBeDisabled()
    await expect(field).toHaveValue('归舟')
    await button(p, '创建').click()
    await expect(p.getByRole('heading', { name: '归舟' })).toBeVisible()
    expect(requests[0].key).toBeTruthy()
    expect(JSON.parse(requests[0].body!).client_chapter_id).toBeTruthy()
    expect(requests).toEqual(Array(3).fill(requests[0]))
    await p.reload()
    await expect(p.locator('.leftPane').getByText('归舟', { exact: true })).toHaveCount(1)
  })

test('首次建章明确被拒绝后可修正标题再提交', async ({ page: p }) => {
  await start(p)
  await original(p)
  await p.route('**/chapters', (r) => r.fulfill({ status: 422, json: { message: '请修改标题' } }), {
    times: 1,
  })
  await p.getByTitle('新建章节').click()
  const field = p.getByLabel('章节标题', { exact: true })
  await field.fill('原题')
  await button(p, '创建').click()
  await expect(p.getByText('请修改标题')).toBeVisible()
  await field.fill('新题')
  await button(p, '创建').click()
  await expect(p.getByRole('heading', { name: '新题' })).toBeVisible()
})
