import { expect, test, type Page } from '@playwright/test'
import { button, newBook, start } from './fixture'

async function checkPage(page: Page) {
  const layout = await page.evaluate(() => {
    const root = document.documentElement
    const top = document.querySelector('.top')!.getBoundingClientRect()
    const main = document.querySelector('main')!.getBoundingClientRect()
    return {
      width: root.clientWidth,
      left: main.left,
      railWidth: document.querySelector('.rail')!.getBoundingClientRect().width,
      overflow: root.scrollWidth - root.clientWidth,
      headerWidth: top.width,
      mainWidth: main.width,
      gap: main.top - top.bottom,
      bottom: main.bottom,
    }
  })
  expect(layout.overflow).toBe(0)
  expect(layout.headerWidth).toBe(layout.width)
  const left = layout.width > 820 ? layout.railWidth : 0
  expect(layout.left).toBeCloseTo(left)
  expect(layout.mainWidth + left).toBeCloseTo(layout.width)
  if (layout.width > 820) expect(layout.gap).toBeCloseTo(0)
  else expect(layout.gap).toBeLessThanOrEqual(110)
  expect(layout.bottom).toBeGreaterThanOrEqual(page.viewportSize()!.height)
}

test('创作资源随窗口伸缩，侧栏贴左到底，手机主导航与栏目各占一行', async ({ page }) => {
  await start(page)
  await page.goto('/library')
  await expect(page.getByText('导入资料或新建手记，之后可按作品授权引用。')).toBeVisible()
  const rail = page.locator('.rail')
  for (const [width, height] of [
    [1920, 966],
    [2560, 1440],
    [1280, 720],
    [821, 768],
  ]) {
    await page.setViewportSize({ width, height })
    await checkPage(page)
    const box = (await rail.boundingBox())!
    expect(box.x).toBe(0)
    expect((await page.locator('main.workspace').boundingBox())!.height).toBeCloseTo(
      box.height,
    )
    expect(box.y + box.height).toBeCloseTo(height)
    const profile = (await button(page, '账号菜单').boundingBox())!
    const create = (await button(page, '新建手记').boundingBox())!
    expect(profile.x + profile.width).toBeCloseTo(create.x + create.width, 0)
    expect(width - create.x - create.width).toBeLessThanOrEqual(48)
  }
  for (const width of [820, 390, 320]) {
    await page.setViewportSize({ width, height: 640 })
    await checkPage(page)
    await expect(rail.locator('nav')).toHaveCount(2)
    for (const nav of await rail.locator('nav').all()) {
      expect((await nav.boundingBox())!.height).toBeLessThan(50)
      if (width >= 390) expect(await nav.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
    }
  }
  await page.setViewportSize({ width: 1280, height: 360 })
  await button(page, '新建手记').click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await button(page, '关闭').click()
  await expect(rail.getByRole('link', { name: '回收站' })).toHaveCount(0)
  await rail.getByRole('link', { name: '作品书架' }).click()
  await rail.getByRole('link', { name: '回收站' }).click()
  await expect(page.getByRole('heading', { name: '回收站' })).toBeVisible()
})

test('书架和任务页使用可用宽高，长内容可以滚到末尾', async ({ page }) => {
  await start(page)
  await page.setViewportSize({ width: 2560, height: 1440 })
  await checkPage(page)
  const banner = (await page.locator('.landscape').boundingBox())!
  expect(banner.width).toBeGreaterThanOrEqual(2560 - (await page.locator('.rail').boundingBox())!.width - 96)
  await page.setViewportSize({ width: 390, height: 640 })
  await checkPage(page)
  const footer = page.locator('footer')
  await footer.scrollIntoViewIfNeeded()
  await expect(footer).toBeInViewport()
  await page.setViewportSize({ width: 1440, height: 960 })
  await newBook(page)
  await page.goto('/')
  const book = page.locator('.books article')
  await expect(book).toBeVisible()
  const columns = () =>
    page
      .locator('.books')
      .evaluate((el) => getComputedStyle(el).gridTemplateColumns.split(' ').length)
  const initial = await columns()
  await page.setViewportSize({ width: 2560, height: 1440 })
  expect(await columns()).toBeGreaterThan(initial)
  await checkPage(page)
  await page.goto('/tasks')
  await expect(page.getByRole('heading', { name: '任务与通知' })).toBeVisible()
  await page.setViewportSize({ width: 1920, height: 1200 })
  await checkPage(page)
})

test('写作台恢复布局后可打开本书自动调用，切换视口保留弹窗', async ({ page }) => {
  await start(page)
  await newBook(page)
  const layoutURL = '**/branches/*/workspace'
  let release!: () => void
  const pending = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(
    layoutURL,
    async (route) => {
      await pending
      await route.continue()
    },
    { times: 1 },
  )
  const request = page.waitForRequest(layoutURL)
  await page.reload()
  const settings = button(page, '本书自动调用')
  try {
    await request
    await expect(settings).toBeDisabled()
  } finally {
    release()
  }
  await settings.click()
  const modal = page.getByRole('dialog', { name: '本书自动调用' })
  for (const [width, height] of [
    [1920, 966],
    [390, 750],
  ]) {
    await page.setViewportSize({ width, height })
    await expect(modal).toBeInViewport()
    expect(await page.locator('main.desk').boundingBox()).toEqual({ x: 0, y: 0, width, height })
  }
  await button(page, '关闭').click()
  await expect(modal).toHaveCount(0)
})
