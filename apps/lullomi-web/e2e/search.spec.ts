import { test, expect, type Page } from '@playwright/test'
import { button, start, newBook, original, finalize } from './fixture'

async function search(p: Page, word: string) {
  await p.getByLabel('搜索关键词', { exact: true }).fill(word)
  await button(p, '搜索').click()
}
async function capture(p: Page, name: string) {
  await expect
    .poll(() => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    .toBe(true)
  if (process.env.LULLOMI_CAPTURE)
    await p.screenshot({ path: process.env.LULLOMI_CAPTURE + '/' + name + '.png', fullPage: true })
}

test('旧稿搜索按段定位，保留中文与表情，已换版时只读查看定稿', async ({ page: p }) => {
  await start(p)
  await original(p)
  const editor = p.locator('.tiptap')
  await editor.fill('靠岸。\n🌊灯塔在东。\n灯塔在西。')
  await finalize(p)
  await editor.fill('海上没有灯塔。')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  await p.getByTitle('查找', { exact: true }).click()
  await search(p, '灯塔')
  await expect(p.locator('article mark')).toHaveCount(3)
  await capture(p, 'search')
  await p.getByLabel('包含草稿').uncheck()
  await expect(p.locator('article mark')).toHaveCount(2)
  await button(p, '查看定稿').first().click()
  await expect(p.getByRole('dialog').locator('mark')).toHaveText('灯塔')
  await button(p, '关闭').click()
  await p.getByLabel('包含草稿').check()
  await expect(p.locator('article mark')).toHaveCount(3)
  await p.setViewportSize({ width: 390, height: 844 })
  const filters = button(p, '查找范围')
  await expect(filters).toHaveAttribute('aria-expanded', 'false')
  await capture(p, 'search-mobile')
  await filters.click()
  await expect(p.getByLabel('包含草稿')).toBeVisible()
  await capture(p, 'search-mobile-filters')
  await filters.click()
  await expect(p.getByLabel('包含草稿')).toBeHidden()
  await button(p, '定位').click()
  await expect(editor).toHaveText('海上没有灯塔。')
  await expect.poll(() => p.evaluate(() => window.getSelection()?.toString())).toBe('灯塔')
  expect(decodeURIComponent(p.url())).not.toContain('灯塔')
})

test('搜索仅展示已授权素材，切书清空结果，定位人物和设定', async ({ page: p }) => {
  await start(p)
  await newBook(p)
  await p.getByText('作品概览与资料').click()
  const dialog = p.getByRole('dialog')
  for (const [tab, title, body] of [
    ['世界观', '东海', '潮汐改变水路'],
    ['人物档案', '许安', '观察潮汐'],
  ]) {
    await button(p, tab).first().click()
    await button(p, '新增').click()
    await dialog.getByLabel('名称', { exact: true }).fill(title)
    await dialog.getByLabel('内容', { exact: true }).fill(body)
    await button(p, '保存').click()
    await expect(dialog).toBeHidden()
  }
  await p.goto('/library')
  await button(p, '新建手记').click()
  await p.getByLabel('标题').fill('航海表')
  await p.getByLabel('手记正文').fill('潮汐在变化')
  await button(p, '保存手记').click()
  await p.getByTitle('搜索', { exact: true }).click()
  const quick = p.getByRole('search', { name: '顶栏搜索' })
  await quick.getByRole('searchbox').fill('潮汐')
  await quick.getByRole('button', { name: '搜索', exact: true }).click()
  await expect(p.getByLabel('搜索关键词', { exact: true })).toHaveValue('潮汐')
  await expect(button(p, '素材 0')).toBeVisible()
  await button(p, '人物 1').click()
  await expect(p.locator('article')).toContainText('许安')
  await button(p, '设定 1').click()
  await expect(p.locator('article')).toContainText('东海')
  await button(p, '定位').click()
  await expect(p.getByRole('heading', { name: '东海' })).toBeVisible()
  await p.goto('/library')
  await button(p, '授权引用').click()
  await expect(button(p, '撤销引用')).toBeVisible()
  await p.goto('/search')
  await search(p, '潮汐')
  await button(p, '素材 1').click()
  await expect(p.locator('article')).toContainText('航海表')
  await button(p, '定位').click()
  await expect(p.getByText('潮汐在变化')).toBeVisible()
  await expect(button(p, '撤销引用')).toBeVisible()
  await p.goto('/new')
  await p.getByLabel('书名', { exact: true }).fill('新港')
  await button(p, '创建并写第一章').click()
  await expect(p.locator('.tiptap')).toBeVisible()
  await p.goto('/search')
  await p.getByLabel('选择作品').selectOption({ label: '雾港' })
  await search(p, '潮汐')
  await button(p, '人物 1').click()
  await expect(p.locator('article')).toContainText('许安')
  await button(p, '定位').click()
  await expect(p.getByText('观察潮汐')).toBeVisible()
  await p.goto('/search')
  await p.getByLabel('选择作品').selectOption({ label: '雾港' })
  await search(p, '潮汐')
  await button(p, '人物 1').click()
  await expect(p.locator('article')).toContainText('许安')
  await p.getByLabel('选择作品').selectOption({ label: '新港' })
  await expect(p.locator('article')).toHaveCount(0)
  await search(p, '潮汐')
  await expect(button(p, '人物 0')).toBeVisible()
  await expect(button(p, '素材 0')).toBeVisible()
})

test('定位前换版不会误选，搜索词不进入地址', async ({ page: p, context }) => {
  await start(p)
  await newBook(p)
  const url = p.url()
  await p.locator('.tiptap').fill('🌊停泊在此')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  await p.getByTitle('查找', { exact: true }).click()
  await search(p, '停泊')
  await expect(button(p, '定位')).toBeVisible()
  const other = await context.newPage()
  await other.goto(url)
  await other.locator('.tiptap').fill('改写之后')
  await expect(other.getByText('已同步', { exact: true })).toBeVisible()
  await button(p, '定位').click()
  await expect(p.getByRole('alert')).toContainText('原文已变化')
  await expect(p.locator('.tiptap')).toHaveText('改写之后')
  expect(decodeURIComponent(p.url())).not.toContain('停泊')
})

test('书架直接搜索全部作品，切换范围后能定位同名章节', async ({ page: p }) => {
  await start(p)
  await newBook(p)
  const editor = p.locator('.tiptap')
  const harbor = new URL(p.url()).pathname
  await editor.fill('白帆与灯塔。')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  await p.goto('/new')
  await p.getByLabel('书名', { exact: true }).fill('渡口')
  await button(p, '创建并写第一章').click()
  await editor.fill('白帆与海鸥。')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  const ferry = new URL(p.url()).pathname
  await p.goto('/')
  const trigger = p.getByTitle('搜索', { exact: true })
  await trigger.click()
  const quick = p.getByLabel('顶栏关键词')
  await expect(quick).toHaveAttribute('placeholder', '搜索全部作品')
  await quick.fill('白帆')
  await quick.press('Enter')
  await expect(p).toHaveURL(/\/search$/)
  const scope = p.getByLabel('选择作品')
  await expect(scope).toHaveValue('')
  await expect(p.locator('article mark')).toHaveCount(2)
  await expect(p.getByText('问这本书')).toHaveCount(0)
  await expect(p.getByText('跨章替换')).toHaveCount(0)
  await expect(p.getByLabel('选择分卷')).toHaveCount(0)
  await capture(p, 'search-all')
  const second = await scope.locator('option').last().innerText()
  const word = second === '雾港' ? '灯塔' : '海鸥'
  await scope.selectOption({ label: second })
  await expect(p.getByLabel('搜索关键词', { exact: true })).toHaveValue('白帆')
  await expect(p.locator('article')).toHaveCount(1)
  await expect(p.locator('article')).toContainText(word)
  await expect(p.getByLabel('选择分卷')).toBeVisible()
  await scope.selectOption({ label: '全部作品' })
  await expect(p.locator('article mark')).toHaveCount(2)
  await p.goto('/')
  await p.setViewportSize({ width: 390, height: 844 })
  await trigger.click()
  await quick.fill(word)
  await quick.press('Enter')
  await expect(p.locator('article')).toHaveCount(1)
  await expect(p.locator('article')).toContainText('《' + second + '》')
  await capture(p, 'search-all-mobile')
  await button(p, '定位').click()
  await expect(editor).toContainText(word)
  expect(new URL(p.url()).pathname).toBe(second === '雾港' ? harbor : ferry)
  await expect.poll(() => p.evaluate(() => window.getSelection()?.toString())).toBe(word)

  await p.setViewportSize({ width: 1440, height: 960 })
  await finalize(p)
  await editor.fill('船已离岸。')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  await p.goto('/search')
  await search(p, word)
  await expect(button(p, '引用到本章')).toHaveCount(0)
  await button(p, '查看定稿').click()
  const dialog = p.getByRole('dialog')
  await expect(dialog).toContainText('《' + second + '》')
  await expect(dialog.locator('mark')).toHaveText(word)
  await dialog.getByRole('link', { name: '打开当前草稿' }).click()
  await expect(editor).toHaveText('船已离岸。')
  expect(new URL(p.url()).pathname).toBe(second === '雾港' ? harbor : ferry)
})

test('多书检索只显示当前账号的内容，作品页搜索沿用明确的作品', async ({ page: p, browser }) => {
  await start(p)
  await newBook(p)
  const bookPath = new URL(p.url()).pathname.split('/write')[0]
  await p.locator('.tiptap').fill('白帆与灯塔。')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  const other = await browser.newPage({ baseURL: new URL(p.url()).origin })
  try {
    await start(other)
    await newBook(other)
    await other.locator('.tiptap').fill('白帆与海鸥。')
    await expect(other.getByText('已同步', { exact: true })).toBeVisible()
    await other.goto('/search')
    await search(other, '灯塔')
    await expect(button(other, '正文 0')).toBeVisible()
    await search(other, '白帆')
    await expect(other.locator('article')).toHaveCount(1)
    await expect(other.locator('article')).toContainText('海鸥')
    await p.goto('/search')
    await search(p, '白帆')
    await expect(p.locator('article')).toHaveCount(1)
    await expect(p.locator('article')).toContainText('灯塔')
    await p.goto(bookPath)
    await p.getByTitle('搜索', { exact: true }).click()
    const input = p.getByLabel('顶栏关键词')
    await expect(input).toHaveAttribute('placeholder', '搜索当前作品')
    await input.fill('灯塔')
    await input.press('Enter')
    await expect(p.getByLabel('选择作品')).toHaveValue(bookPath.split('/').at(-1)!)
    await expect(p.locator('article mark')).toHaveText('灯塔')
  } finally {
    await other.context().close()
  }
})

test('多书检索部分失败后可重试，跨书翻页、切分类与改词互不干扰', async ({ page: p }) => {
  const books = ['雾港', '渡口'].map((title, i) => ({
    id: 'b' + i,
    main_branch_id: 'm' + i,
    title,
  }))
  let fail = true
  const directories: string[] = []
  await p.route('**/api/v1/**', async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    if (path.endsWith('/me'))
      return route.fulfill({ json: { id: 'author', display_name: '作者', preferences: {} } })
    if (path.endsWith('/auth/csrf')) return route.fulfill({ json: { csrf_token: 'fixture' } })
    if (path.endsWith('/chapters') || path.endsWith('/volumes')) directories.push(path)
    if (!path.endsWith('/search/results'))
      return route.fulfill({
        json: { items: path.endsWith('/projects') ? books : [], next_cursor: null },
      })
    const first = path.endsWith('/projects/b0/branches/m0/search/results')
    if (!first && fail) {
      fail = false
      return route.fulfill({ status: 503, json: { message: '请重试' } })
    }
    const { q, category, cursor, limit } = req.postDataJSON()
    const counts = {
      text: q === '灯塔' ? (first ? 12 : 5) : Number(!first),
      entity: Number(!first),
      world: 0,
      asset: 0,
    }
    const n = category === 'text' ? counts.text : counts.entity
    const items = Array.from({ length: Math.min(limit, n - cursor) }, (_, i) => ({
      id: 'row' + (cursor + i),
      title: category === 'text' ? '来信' : '许安',
      paragraph: cursor + i + 1,
      before: '远处的',
      match: q,
      after: '。',
      is_draft: true,
    }))
    return route.fulfill({
      json: { counts, items, next_cursor: cursor + limit < n ? cursor + limit : null },
    })
  })
  await p.goto('/search')
  const input = p.getByLabel('搜索关键词', { exact: true })
  await expect(input).toHaveAttribute('placeholder', '搜索全部作品的正文')
  await search(p, '灯塔')
  await expect(p.getByRole('alert')).toContainText('1 部作品检索失败')
  await expect(button(p, '正文 12')).toBeVisible()
  await button(p, '重试').click()
  await expect(button(p, '正文 17')).toBeVisible()
  await expect(p.getByRole('alert')).toHaveCount(0)
  await button(p, '下一页').click()
  const rows = p.locator('article')
  await expect(rows).toHaveCount(7)
  await expect(rows.first()).toContainText('第 11 段')
  await expect(rows.filter({ hasText: '《雾港》' })).toHaveCount(2)
  await expect(rows.filter({ hasText: '《渡口》' })).toHaveCount(5)
  await button(p, '人物 1').click()
  await expect(rows).toHaveCount(1)
  await expect(rows).toContainText('许安')
  await button(p, '正文 17').click()
  await button(p, '下一页').click()
  await expect(rows).toHaveCount(7)
  await p.getByTitle('搜索', { exact: true }).click()
  await p.getByLabel('顶栏关键词').fill('白帆')
  await p.getByLabel('顶栏关键词').press('Enter')
  await expect(rows.locator('mark')).toHaveText('白帆')
  await expect(button(p, '正文 1')).toBeVisible()
  expect(directories).toHaveLength(0)
  const slow = p.waitForRequest(
    (req) => req.url().endsWith('/search/results') && req.postDataJSON().q === '迟到',
  )
  let release!: () => void
  const hold = new Promise<void>((resolve) => {
    release = resolve
  })
  await p.route('**/search/results', async (route) => {
    if (route.request().postDataJSON().q === '迟到') await hold
    await route.fallback()
  })
  await search(p, '迟到')
  await slow
  try {
    await search(p, '白帆')
    await expect(rows.locator('mark')).toHaveText('白帆')
  } finally {
    release()
  }
  await button(p, '《渡口》').click()
  await expect(p.getByLabel('选择作品')).toHaveValue('b1')
  await expect(rows.locator('mark')).toHaveText('白帆')
  expect(directories).toHaveLength(2)
})

test('顶栏展开后才输入，回车和按钮各检索一次，不把词带入历史记录', async ({ page: p }) => {
  // 只使用合成响应，单独覆盖顶栏与搜索页之间的导航。
  const queries: string[] = []
  const books = ['旧港', '雾港'].map((title, i) => ({
    id: 'book' + i,
    main_branch_id: 'main',
    title,
  }))
  await p.route('**/api/v1/**', (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path.endsWith('/me'))
      return route.fulfill({ json: { id: 'reader', display_name: '作者', preferences: {} } })
    if (path.endsWith('/auth/csrf')) return route.fulfill({ json: { csrf_token: 'fixture' } })
    if (path.endsWith('/search/results')) {
      const { q } = request.postDataJSON()
      queries.push(request.method() + ' ' + path + ' ' + q)
      return route.fulfill({
        json: {
          counts: { text: 1, entity: 0, world: 0, asset: 0 },
          next_cursor: null,
          items: [
            {
              id: 'one',
              title: '靠岸',
              paragraph: 1,
              before: '看见',
              match: q,
              after: '。',
              is_draft: true,
            },
          ],
        },
      })
    }
    return route.fulfill({
      json: { items: path.endsWith('/projects') ? books : [], next_cursor: null },
    })
  })
  await p.goto('/tasks')
  const trigger = p.getByTitle('搜索', { exact: true })
  const quick = p.getByRole('search', { name: '顶栏搜索' })
  const input = quick.getByRole('searchbox')
  await expect(p.getByLabel('选择作品')).toBeEnabled()
  await p.getByRole('button', { name: '账号菜单' }).click()
  await p.getByLabel('导航布局').selectOption('mixed')
  for (const width of [1890, 1081, 1024, 821]) {
    await p.setViewportSize({ width, height: 840 })
    const task = p.getByRole('link', { name: '任务', exact: true })
    const taskBefore = await task.boundingBox()
    const iconBefore = await trigger.locator('svg').boundingBox()
    await trigger.click()
    await expect(input).toBeFocused()
    await expect(input).toHaveAttribute('placeholder', '搜索全部作品')
    const icon = quick.getByRole('button', { name: '搜索', exact: true }).locator('svg')
    expect(await icon.boundingBox()).toEqual(iconBefore)
    expect(await task.boundingBox()).toEqual(taskBefore)
    const nav = (await p.locator('.top nav').boundingBox())!
    expect((await quick.boundingBox())!.x).toBeGreaterThan(nav.x + nav.width)
    await input.press('Escape')
  }
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.getByLabel('选择作品').selectOption('book1')
  await expect(p).toHaveURL(/\/tasks\?book=book1$/)
  await trigger.click()
  await expect(input).toHaveAttribute('placeholder', '搜索当前作品')
  await expect(input).toBeFocused()
  await input.fill('   ')
  await input.press('Enter')
  await expect(quick.getByRole('button', { name: '搜索', exact: true })).toBeDisabled()
  await input.fill('试写')
  await input.dispatchEvent('compositionstart')
  await input.press('Enter')
  await input.dispatchEvent('compositionend')
  await expect(input).toBeFocused()
  await expect(p).toHaveURL(/\/tasks\?book=book1$/)
  expect(queries).toEqual([])
  await input.press('Escape')
  await expect(trigger).toBeFocused()
  await trigger.click()
  await expect(input).toHaveValue('')
  await input.fill('取消')
  await quick.getByRole('button', { name: '取消搜索' }).click()
  await expect(trigger).toBeFocused()
  await trigger.click()
  await input.fill('  灯塔🌊  ')
  await input.press('Enter')
  await expect(p.locator('article mark')).toHaveText('灯塔🌊')
  await expect(p.getByLabel('选择作品')).toHaveValue('book1')
  await expect(p.getByLabel('搜索关键词', { exact: true })).toHaveValue('灯塔🌊')
  await p.setViewportSize({ width: 390, height: 844 })
  await trigger.click()
  await input.fill('海风')
  await capture(p, 'header-search-mobile')
  await quick.getByRole('button', { name: '搜索', exact: true }).click()
  await expect(p.locator('article mark')).toHaveText('海风')
  await expect(quick).toBeHidden()
  const endpoint = 'POST /api/v1/projects/book1/branches/main/search/results '
  expect(queries).toEqual([endpoint + '灯塔🌊', endpoint + '海风'])
  const historyData = await p.evaluate(() =>
    JSON.stringify([
      decodeURIComponent(location.href),
      history.state,
      localStorage,
      sessionStorage,
    ]),
  )
  expect(historyData).not.toMatch(/灯塔|海风/)
  await p.reload()
  await expect(p.getByLabel('搜索关键词', { exact: true })).toHaveValue('')
  await expect(p.locator('article')).toHaveCount(0)
  expect(queries).toHaveLength(2)
  await p.goto('/tasks?notice=1&book=book1')
  await trigger.click()
  await expect(input).toHaveAttribute('placeholder', '搜索全部作品')
  await input.fill('舟')
  await input.press('Enter')
  await expect(p.locator('article mark')).toHaveCount(2)
  books.length = 0
  await p.goto('/')
  await trigger.click()
  await input.fill('舟')
  await input.press('Enter')
  await expect(p.getByRole('heading', { name: '还没有作品' })).toBeVisible()
  await expect(p.getByRole('link', { name: '新建作品' })).toBeVisible()
  await expect(p.getByRole('link', { name: '导入旧稿' })).toBeVisible()
  expect(queries).toHaveLength(4)
})
