import { test, expect, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { button, start, newBook, finalize } from './fixture'

async function capture(p: Page, name: string) {
  await expect
    .poll(() => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    .toBe(true)
  if (process.env.LULLOMI_CAPTURE)
    await p.screenshot({ path: process.env.LULLOMI_CAPTURE + '/' + name + '.png', fullPage: true })
}
async function exported(p: Page) {
  await start(p)
  await newBook(p)
  await p.locator('.tiptap').fill('轻舟夜行。')
  await finalize(p)
  await p.goto('/export')
  await p.getByLabel('导出作品 雾港').check()
  await p.getByLabel('个人资料包').uncheck()
  await button(p, '生成 1 个文件').click()
  const [file] = await Promise.all([
    p.waitForEvent('download'),
    button(p, '下载雾港 · 作品包').click(),
  ])
  return {
    name: '雾港.json',
    mimeType: 'application/json',
    buffer: await readFile(await file.path()),
  }
}

test('损坏的作品包取消旧预览，可重新选择，确认前不创建副本', async ({ page: p }) => {
  const file = await exported(p)
  await p.goto('/restore')
  const picker = p.getByLabel('选择文件')
  await picker.setInputFiles(file)
  await expect(p.getByText('本次恢复 1 本')).toBeVisible()
  await expect(p.getByLabel('恢复后的书名')).toHaveValue('雾港')
  await expect(picker).toHaveValue(/雾港[.]json$/)
  await expect(p.getByText('1 章 · 5 字', { exact: true })).toBeVisible()
  await expect(p.getByText(/已定稿 1 章/)).toBeVisible()
  await expect(p.getByText(/已有同名书/)).toBeVisible()
  await capture(p, 'restore-book')
  const changed = JSON.parse(file.buffer.toString())
  changed.books[0].title = '已更改'
  await picker.setInputFiles({ ...file, buffer: Buffer.from(JSON.stringify(changed)) })
  await expect(p.getByRole('alert')).toContainText('校验值')
  await expect(p.getByText(/检查依赖/)).toHaveAttribute('aria-current', 'step')
  await expect(button(p, '恢复为新书')).toHaveCount(0)
  await expect(p.getByRole('link', { name: '导入旧稿' })).toBeVisible()
  await capture(p, 'restore-failed')
  await p.setViewportSize({ width: 390, height: 844 })
  await picker.setInputFiles({ ...file, buffer: Buffer.from('invalid') })
  await expect(p.getByRole('alert')).toContainText('格式')
  await capture(p, 'restore-failed-mobile')
  const [choose] = await Promise.all([
    p.waitForEvent('filechooser'),
    button(p, '另选作品包').click(),
  ])
  await choose.setFiles(file)
  await expect(p.getByRole('alert')).toHaveCount(0)
  await expect(p.getByLabel('恢复后的书名')).toBeVisible()
  await capture(p, 'restore-book-mobile')
  await button(p, '取消').click()
  await expect(p.getByLabel('恢复后的书名')).toHaveCount(0)
  await p.goto('/')
  await expect(p.locator('.books article')).toHaveCount(1)
})

test('作品包在空书架同名恢复，改名副本丢回执后可安全重试并打开', async ({
  page: p,
  browser,
  baseURL,
}) => {
  const file = await exported(p)
  const other = await browser.newPage({ baseURL })
  await start(other)
  await other.getByRole('link', { name: '管理备份' }).click()
  await other.getByLabel('选择文件').setInputFiles(file)
  await button(other, '恢复为新书').click()
  await other.getByRole('link', { name: '打开恢复的作品' }).click()
  await expect(other.getByRole('heading', { name: '雾港', exact: true }).first()).toBeVisible()
  await other.getByRole('link', { name: '继续写作' }).click()
  await expect(other.locator('.tiptap')).toHaveText('轻舟夜行。')
  await other.close()
  await p.goto('/restore')
  await p.getByLabel('选择文件').setInputFiles(file)
  await p.getByLabel('恢复后的书名').fill('  ')
  await expect(button(p, '恢复为新书')).toBeDisabled()
  await p.getByLabel('恢复后的书名').fill('返航')
  const keys: string[] = []
  await p.route('**/project-restores/*/commit', async (route) => {
    keys.push(route.request().headers()['idempotency-key'])
    if (keys.length === 1) {
      await route.fetch()
      await route.abort()
      return
    }
    await route.continue()
  })
  await button(p, '恢复为新书').click()
  await expect(p.getByRole('alert')).toContainText('回执')
  await expect(p.getByLabel('恢复后的书名')).not.toBeEditable()
  await button(p, '重新确认恢复结果').click()
  await p.getByRole('link', { name: '打开恢复的作品' }).click()
  await expect(p.getByRole('heading', { name: '返航', exact: true }).first()).toBeVisible()
  expect(keys.length).toBe(2)
  expect(new Set(keys).size).toBe(1)
  await p.goto('/')
  await expect(p.locator('.books article')).toHaveCount(2)
  await expect(p.getByRole('link', { name: '打开雾港' })).toHaveCount(1)
  await expect(p.getByRole('link', { name: '打开返航' })).toHaveCount(1)
})
