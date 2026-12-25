import { test, expect, type Page } from '@playwright/test'
import { button, start } from './fixture'

async function capture(p: Page, name: string) {
  await expect
    .poll(() => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    .toBeTruthy()
  if (process.env.LULLOMI_CAPTURE)
    await p.screenshot({ path: process.env.LULLOMI_CAPTURE + '/' + name + '.png', fullPage: true })
}

test('策划对话没有模型也能预览，另页配置后保留灵感且不建书', async ({ page: p }) => {
  await start(p)
  await p.setViewportSize({ width: 390, height: 844 })
  await p.goto('/new')
  await button(p, 'AI 对话').click()
  const writes: string[] = []
  p.on('request', (r) => {
    if (r.method() !== 'GET' && r.url().includes('/api/v1/projects')) writes.push(r.method())
  })
  const question = p.getByLabel('本轮问题')
  await question.fill('   ')
  await expect(button(p, '预览')).toBeDisabled()
  await question.fill('潮水退去后，沙滩上多了一座灯塔。')
  await expect(button(p, '预览')).toBeEnabled()
  await expect(button(p, '发送')).toBeDisabled()
  await button(p, '预览').click()
  const dialog = p.getByRole('dialog')
  await expect(dialog).toContainText('沙滩上多了一座灯塔')
  await expect(button(p, '确认发送')).toBeDisabled()
  await expect(dialog.getByRole('textbox')).toHaveCount(0)
  await capture(p, 'discussion-no-model')
  const [setup] = await Promise.all([
    p.waitForEvent('popup'),
    dialog.getByRole('link', { name: '配置模型连接' }).click(),
  ])
  await setup.getByLabel('显示名称').fill('策划测试')
  await setup.getByLabel('服务地址').fill('http://127.0.0.1:18646/v1')
  await setup.getByLabel('模型名称').fill('local')
  await button(setup, '保存连接').click()
  await expect(button(setup, '测试连接')).toBeVisible()
  await setup.close()
  await dialog.getByRole('button', { name: '刷新模型' }).click()
  await expect(dialog).toContainText('127.0.0.1:18646')
  await expect(button(p, '确认发送')).toBeEnabled()
  await button(p, '关闭').click()
  await expect(question).toHaveValue('潮水退去后，沙滩上多了一座灯塔。')
  expect(writes).toEqual([])
})

test('引导策划跨入口保留，跳步、锁定、保存退出，再从同书直接开写', async ({ page: p }) => {
  await start(p)
  await p.getByRole('link', { name: /灵感策划/ }).click()
  await expect(p.getByLabel('一句话灵感', { exact: true })).toBeVisible()
  await p.getByLabel('书名', { exact: true }).fill('旧灯塔')
  await p.getByLabel('一句话灵感', { exact: true }).fill('站长收到未来的信')
  await button(p, '下一步').click()
  await p.getByLabel('题材', { exact: true }).fill('悬疑')
  await button(p, '下一步').click()
  await p.getByLabel('主角与目标', { exact: true }).fill('站长想离开海岛')
  await button(p, '锁定主角与目标').click()
  await expect(p.getByLabel('主角与目标', { exact: true })).not.toBeEditable()
  await capture(p, 'new-wizard')
  await button(p, 'AI 对话').click()
  await expect(p.getByRole('link', { name: '配置模型连接' })).toBeVisible()
  await button(p, '引导策划').click()
  await button(p, '跳过').click()
  await expect(p.getByLabel('主线与支线', { exact: true })).toBeVisible()
  await button(p, '上一步').click()
  await button(p, '保存并退出').click()
  await p.getByRole('link', { name: '旧灯塔', exact: true }).click()
  await p.getByRole('link', { name: '继续策划' }).click()
  await expect(p.getByLabel('主角与目标', { exact: true })).toHaveValue('站长想离开海岛')
  await expect(p.getByLabel('主角与目标', { exact: true })).not.toBeEditable()
  await p.setViewportSize({ width: 390, height: 844 })
  await capture(p, 'new-wizard-mobile')
  await button(p, '解锁主角与目标').click()
  await p.getByLabel('主角与目标', { exact: true }).fill('站长想找到寄信的人')
  await button(p, '直接进入写作台').click()
  await expect(p.locator('.tiptap')).toBeVisible()
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.getByText('作品概览与资料').click()
  await button(p, '故事大纲').click()
  await expect(p.getByText(/主角与目标：站长想找到寄信的人/)).toBeVisible()
  await expect(p.getByText(/主角与目标：站长想离开海岛/)).toBeVisible()
  await expect(p.getByText('还没有大纲，可以从一张剧情卡开始。')).toBeVisible()
})

test('新书创建回执丢失后手动重试只建一本、第一章只建一次', async ({ page: p }) => {
  await start(p)
  await p.goto('/new')
  let interrupted = false
  await p.route('**/api/v1/projects', async (route) => {
    if (!interrupted && route.request().method() === 'POST') {
      interrupted = true
      await route.fetch()
      await route.abort()
      return
    }
    await route.continue()
  })
  await p.getByLabel('书名', { exact: true }).fill('同一盏灯')
  await button(p, '创建并写第一章').click()
  await expect(p.getByRole('alert')).toBeVisible()
  await button(p, '创建并写第一章').click()
  await expect(p.locator('.tiptap')).toBeVisible()
  const first = p.url()
  await p.goto('/')
  await expect(p.getByRole('link', { name: '打开同一盏灯' })).toHaveCount(1)
  await p.getByRole('link', { name: '同一盏灯', exact: true }).click()
  await p.getByRole('link', { name: '继续策划' }).click()
  await button(p, '直接进入写作台').click()
  await expect(p.locator('.tiptap')).toBeVisible()
  await expect(p.getByText('未命名章节', { exact: true }).first()).toBeVisible()
  await expect(p).toHaveURL(first)
  await p.getByText('作品概览与资料').click()
  await expect(p.getByText('已定稿 0 / 1 章', { exact: true })).toBeVisible()
})

test('无模型建书预览私人封面，作品设置跨端保存状态、语言、目标和恢复默认封面', async ({
  page: p,
  context,
}) => {
  await start(p)
  await p.goto('/new')
  await p.getByLabel('书名', { exact: true }).fill('夜航')
  await p.getByLabel('创作语言').selectOption('zh-Hant')
  const picker = p.getByLabel('上传封面')
  await picker.setInputFiles({
    name: '坏图.png',
    mimeType: 'image/png',
    buffer: Buffer.from('损坏'),
  })
  await expect(p.getByRole('alert')).toContainText('图片')
  const data = await p.evaluate(() => {
    const c = document.createElement('canvas')
    c.width = 320
    c.height = 480
    const ctx = c.getContext('2d')!
    const g = ctx.createLinearGradient(0, 0, 0, 480)
    g.addColorStop(0, '#123737')
    g.addColorStop(1, '#527a78')
    ctx.fillStyle = g
    ctx.fillRect(0, 0, 320, 480)
    ctx.fillStyle = '#f2dfb2'
    ctx.font = '46px serif'
    ctx.fillText('夜 航', 97, 112)
    ctx.beginPath()
    ctx.arc(234, 290, 29, 0, 2 * Math.PI)
    ctx.fill()
    ctx.fillStyle = '#163b3c'
    ctx.fillRect(0, 337, 320, 143)
    return c.toDataURL().split(',')[1]
  })
  await picker.setInputFiles({
    name: '夜航.png',
    mimeType: 'image/png',
    buffer: Buffer.from(data, 'base64'),
  })
  await expect(button(p, '使用默认封面')).toBeVisible()
  await capture(p, 'new-cover')
  await button(p, '创建并写第一章').click()
  await expect(p.locator('.tiptap')).toBeVisible()
  await p.getByText('作品概览与资料').click()
  await button(p, '作品设置').click()
  await expect(p.getByLabel('创作语言')).toHaveValue('zh-Hant')
  await expect(p.locator('.cover img').last()).toBeVisible()
  const second = await context.newPage()
  await second.goto(p.url())
  await expect(second.getByLabel('书名', { exact: true })).toHaveValue('夜航')
  await p.getByLabel('题材', { exact: true }).fill('悬疑')
  await p.getByLabel('连载状态').selectOption('paused')
  await p.getByLabel('完本目标').fill('100000')
  await p.getByLabel('简介', { exact: true }).fill('收到一封来自旧港的信。')
  await button(p, '保存修改').click()
  await expect(p.getByRole('status')).toContainText('设置已保存')
  await second.getByLabel('书名', { exact: true }).fill('旧名')
  await button(second, '保存修改').click()
  await expect(second.getByRole('alert')).toContainText('已更新')
  await expect(second.getByLabel('书名', { exact: true })).toHaveValue('旧名')
  await second.close()
  await p.reload()
  await expect(p.getByLabel('完本目标')).toHaveValue('100000')
  await expect(p.getByLabel('连载状态')).toHaveValue('paused')
  await capture(p, 'book-settings')
  await button(p, '自动调用').click()
  await expect(button(p, '保存本书设置')).toBeVisible()
  await button(p, '记忆策略').click()
  await expect(button(p, '记忆审核策略 · 平衡')).toBeVisible()
  await button(p, '隐私').click()
  await expect(p.getByLabel('允许本书使用外部模型')).not.toBeChecked()
  await button(p, '基础信息').click()
  await p.setViewportSize({ width: 390, height: 844 })
  await capture(p, 'book-settings-mobile')
  await p.goto('/')
  const cover = p.getByRole('link', { name: '打开夜航' }).locator('img')
  await expect
    .poll(() => cover.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0)
  await p.getByRole('link', { name: '夜航', exact: true }).click()
  await button(p, '作品设置').click()
  await button(p, '使用默认封面').click()
  await p.getByLabel('简介', { exact: true }).fill('')
  await button(p, '保存修改').click()
  await expect(p.getByRole('status')).toContainText('设置已保存')
  await p.reload()
  await expect(p.getByLabel('简介', { exact: true })).toHaveValue('')
  await expect(p.locator('.cover img')).toHaveCount(0)
})

test('三个创作入口的标题、返回链接与标签对齐，切换后保留表单', async ({ page: p }) => {
  await start(p)
  await p.goto('/new')
  await p.getByLabel('书名', { exact: true }).fill('一座海岛')
  for (const [width, height] of [[1440, 960], [390, 844], [320, 640]]) {
    await p.setViewportSize({ width, height })
    const positions = []
    for (const mode of ['自由创作', '引导策划', 'AI 对话']) {
      await button(p, mode).click()
      await expect(button(p, mode)).toHaveAttribute('aria-pressed', 'true')
      const heading = p.getByRole('heading', { name: '新建作品' })
      const back = p.getByRole('link', { name: '返回书架', exact: true })
      const tabs = p.getByRole('navigation', { name: '创作入口' })
      for (const el of [heading, back, tabs]) await expect(el).toBeInViewport({ ratio: 1 })
      const position = async (el: typeof tabs) => el.evaluate((node) => {
        const { x, y, height } = node.getBoundingClientRect()
        return [x, y, height, getComputedStyle(node).fontSize]
      })
      positions.push(await Promise.all([position(heading), position(back), position(tabs)]))
      if (width === 1440) expect((await tabs.boundingBox())!.x).toBeGreaterThan(900)
      if (mode !== 'AI 对话') await expect(button(p, '保存并退出')).toBeEnabled()
      else await expect(button(p, '保存并退出')).toHaveCount(0)
      await capture(p, 'header-' + width + '-' + mode)
    }
    expect(positions[1]).toEqual(positions[0])
    expect(positions[2]).toEqual(positions[0])
    await button(p, '自由创作').click()
    await expect(p.getByLabel('书名', { exact: true })).toHaveValue('一座海岛')
  }
})
