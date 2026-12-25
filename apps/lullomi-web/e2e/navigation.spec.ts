import { expect, test, type Page } from '@playwright/test'
import { button } from './fixture'

const studyUrl = '**/api/v1/studies/nav-study'
const runsUrl = studyUrl + '/runs?*'
const reportSummary = '渡口的灯在结尾再次出现。'
// 分别匹配生产构建与 Vite 开发服务的按需加载模块。
const modelsModule = /\/(?:assets\/Models-[^/]+\.js|src\/features\/ai\/Models\.vue)(?:\?.*)?$/
const notificationModule = /\/(?:assets\/Library-[^/]+\.js|src\/features\/library\/Library\.vue)(?:\?.*)?$/

async function withHistory(page: Page) {
  const run = {
    id: 'nav-run', task_id: 'nav-task', dimensions: {}, source_version: 1,
    status: 'completed', scope: 'all', selected_count: 1, covered_count: 1, source_available: true,
    report_generation: 1, report_generations: [1],
  }
  await page.route(runsUrl, (route) =>
    route.fulfill({ json: { items: [run], next_cursor: null } }),
  )
  await page.route(studyUrl + '/runs/nav-run', (route) =>
    route.fulfill({ json: { status: run.status, generation: 1, chapters: [], items: [], allowed_actions: [] } }),
  )
  let reads = 0
  await page.route(studyUrl + '/runs/nav-run/report?generation=1', (route) => {
    reads++
    return route.fulfill({
      json: {
        id: 'nav-report', generation: 1, summary: reportSummary,
        coverage: [], gaps: [], findings: [], partial: false,
      },
    })
  })
  return () => reads
}

async function holdResponse(page: Page, url: string | RegExp, reply?: { status?: number; json: unknown }) {
  let release!: () => void
  const pending = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(url, async (route) => {
    await pending
    if (reply) await route.fulfill(reply)
    else await route.fallback()
  }, { times: 1 })
  const requested = page.waitForRequest(url)
  return {
    requested,
    async finish() {
      const request = await requested
      release()
      const response = await request.response()
      await response?.finished()
      // 等待页面处理响应并完成可能触发的路由更新。
      await page.evaluate(() => new Promise<void>((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
      ))
    },
  }
}

async function holdFailedNotification(page: Page) {
  // 生产构建会预加载模块，预加载失败后的正式请求也要失败。
  await page.route(notificationModule, (route) => route.abort())
  return holdResponse(page, notificationModule)
}

test.beforeEach(async ({ page }) => {
  const study = { id: 'nav-study', title: '导航样书', chapters: [], source_available: true }
  await page.route('**/api/v1/**', (request) => {
    const path = new URL(request.request().url()).pathname
    if (path.endsWith('/me'))
      return request.fulfill({ json: { id: 'nav-reader', display_name: '作者', preferences: {} } })
    if (path.endsWith('/studies/nav-study')) return request.fulfill({ json: study })
    return request.fulfill({
      json: { items: path.endsWith('/studies') ? [study] : [], next_cursor: null },
    })
  })
})

test('创作资源下只有个人素材和拆书，切换布局保留输入和详情归属', async ({ page }) => {
  await page.goto('/library')
  const primary = page.getByRole('navigation', { name: '主导航' })
  const local = page.getByRole('navigation', { name: '创作资源栏目' })
  await expect(local.getByRole('link')).toHaveText(['个人素材', '拆书'])
  await expect(page.locator('.rail')).toContainText('创作资源')
  const search = page.getByLabel('搜索手记与资料')
  await search.fill('渡口')
  await button(page, '账号菜单').click()
  await page.getByLabel('导航布局').selectOption({ label: '顶部 + 左侧栏' })
  await expect(page.locator('.top nav')).toBeVisible()
  await expect(page.locator('.rail')).not.toContainText('作品书架')
  await expect(search).toHaveValue('渡口')
  await local.getByText('拆书').click()
  await page.getByRole('link', { name: /导航样书/ }).click()
  await expect(page.getByRole('heading', { name: '确认分析范围' })).toBeVisible()
  await page.reload()
  await expect(page.locator('.top nav')).toBeVisible()
  await expect(primary.locator('[aria-current]')).toHaveText('创作资源')
  await expect(local.locator('[aria-current]')).toHaveText('拆书')
  await page.goBack()
  await expect(page).toHaveURL(/\/study$/)
  await page.goBack()
  await expect(local.locator('[aria-current]')).toHaveText('个人素材')
  await page.goForward()
  await expect(local.locator('[aria-current]')).toHaveText('拆书')
})

test('延迟拆书详情返回后仍停留在通知', async ({ page }) => {
  await withHistory(page)
  const detail = await holdResponse(page, studyUrl)
  await page.goto('/study/nav-study')
  await detail.requested
  await page.getByRole('link', { name: '通知', exact: true }).click()
  await expect(page).toHaveURL('/tasks?notice=1')
  await detail.finish()
  await expect(page).toHaveURL('/tasks?notice=1')
  await expect(page.locator('.top .right a[aria-current]')).toHaveAttribute('aria-label', '通知')
})

for (const first of ['报告列表', '通知页面']) {
  test('历次报告刷新期间切到通知 · ' + first + '先返回', async ({ page }) => {
    await withHistory(page)
    await page.goto('/study/nav-study')
    await button(page, '新建分析').click()
    await expect(page).toHaveURL('/study/nav-study?view=setup')
    const reports = await holdResponse(page, runsUrl)
    await button(page, '历次报告').click()
    await reports.requested
    const notification = await holdResponse(page, notificationModule)
    const link = page.getByRole('link', { name: '通知', exact: true })
    await link.click()
    await notification.requested
    if (first === '报告列表') {
      await reports.finish()
      await notification.finish()
    } else {
      await notification.finish()
      await expect(page).toHaveURL('/tasks?notice=1')
      await reports.finish()
    }
    await expect(page).toHaveURL('/tasks?notice=1')
    await expect(link).toHaveAttribute('aria-current', 'page')
    await expect(page.getByText('暂无通知。')).toBeVisible()
  })
}

test('拆书任务链接解析期间切到通知，旧任务定位不会取消跳转', async ({ page }) => {
  await withHistory(page)
  const detail = await holdResponse(page, studyUrl)
  await page.goto('/study/nav-study?task=nav-task')
  await detail.requested
  const notification = await holdResponse(page, notificationModule)
  await page.getByRole('link', { name: '通知', exact: true }).click()
  await notification.requested
  await detail.finish()
  await notification.finish()
  await expect(page).toHaveURL('/tasks?notice=1')
  await expect(page.getByText('暂无通知。')).toBeVisible()
})

for (const first of ['通知先失败', '详情先返回']) {
  test('通知模块加载失败后继续阅读原拆书报告 · ' + first, async ({ page }) => {
    const reads = await withHistory(page)
    const detail = await holdResponse(page, studyUrl)
    const notification = await holdFailedNotification(page)
    await page.goto('/study/nav-study?run=nav-run')
    await detail.requested
    await page.getByRole('link', { name: '通知', exact: true }).click()
    await notification.requested
    const failure = page.getByText('目标页面加载失败，请重试。')
    if (first === '通知先失败') {
      await notification.finish()
      await expect(failure).toBeVisible()
      await detail.finish()
    } else {
      await detail.finish()
      await expect(page.getByText(reportSummary)).toBeVisible()
      await notification.finish()
    }
    await expect(page).toHaveURL('/study/nav-study?run=nav-run')
    await expect(failure).toBeVisible()
    await expect(page.getByText(reportSummary)).toBeVisible()
    expect(reads()).toBe(1)
  })
}

test('拆书任务定位等候通知加载，失败后打开对应报告', async ({ page }) => {
  const reads = await withHistory(page)
  const detail = await holdResponse(page, studyUrl)
  await page.goto('/study/nav-study?task=nav-task')
  await detail.requested
  const notification = await holdFailedNotification(page)
  await page.getByRole('link', { name: '通知', exact: true }).click()
  await notification.requested
  await detail.finish()
  await expect(page).toHaveURL('/study/nav-study?task=nav-task')
  await notification.finish()
  await expect(page).toHaveURL('/study/nav-study?run=nav-run')
  await expect(page.getByText(reportSummary)).toBeVisible()
  expect(reads()).toBe(1)
})

test('从拆书任务连续点通知和 AI 工具，通知导航取消后仍以最后一次点击为准', async ({ page }) => {
  const reads = await withHistory(page)
  const detail = await holdResponse(page, studyUrl)
  await page.goto('/study/nav-study?task=nav-task')
  await detail.requested
  const notification = await holdResponse(page, notificationModule)
  await page.getByRole('link', { name: '通知', exact: true }).click()
  await notification.requested
  await detail.finish()
  const models = await holdResponse(page, modelsModule)
  await page.getByRole('link', { name: 'AI 工具', exact: true }).click()
  await models.requested
  await notification.finish()
  await expect(page).toHaveURL('/study/nav-study?task=nav-task')
  await models.finish()
  await expect(page).toHaveURL('/models')
  await expect(page.getByRole('heading', { name: '模型管理' })).toBeVisible()
  expect(reads()).toBe(0)
})

async function pendingDeletion(page: Page, status = 200) {
  await page.goto('/study/nav-study')
  await expect(page.getByRole('heading', { name: '历次报告' })).toBeVisible()
  const deletion = await holdResponse(page, studyUrl, {
    status, json: status === 200 ? {} : { message: '删除拆书失败' },
  })
  page.once('dialog', (dialog) => dialog.accept())
  await button(page, '删除拆书').click()
  expect((await deletion.requested).method()).toBe('DELETE')
  return deletion
}

test('删除拆书期间点击历史记录，成功后返回拆书列表', async ({ page }) => {
  const reads = await withHistory(page)
  const deletion = await pendingDeletion(page)
  await page.route('**/api/v1/studies?*', (route) =>
    route.fulfill({ json: { items: [], next_cursor: null } }),
  )
  const entry = page.getByRole('button', { name: /报告总览/ })
  await entry.click({ force: true })
  await deletion.finish()
  await expect(page).toHaveURL('/study')
  await expect(page.getByText(/还没有拆书记录/)).toBeVisible()
  expect(reads()).toBe(0)
})

test('删除拆书失败后恢复历史记录入口', async ({ page }) => {
  await withHistory(page)
  const deletion = await pendingDeletion(page, 503)
  const entry = page.getByRole('button', { name: /报告总览/ })
  await expect(entry).toBeDisabled()
  await deletion.finish()
  await expect(page.getByRole('alert')).toHaveText('删除拆书失败')
  await entry.click()
  await expect(page.getByText(reportSummary)).toBeVisible()
})

for (const outcome of ['成功', '失败']) {
  test('删除拆书成功时通知仍在加载 · 通知加载' + outcome, async ({ page }) => {
    await withHistory(page)
    const deletion = await pendingDeletion(page)
    const fails = outcome === '失败'
    const notification = fails
      ? await holdFailedNotification(page)
      : await holdResponse(page, notificationModule)
    await page.getByRole('link', { name: '通知', exact: true }).click()
    await notification.requested
    await deletion.finish()
    await expect(page.getByRole('heading', { name: '历次报告' })).toHaveCount(0)
    await expect(page).toHaveURL('/study/nav-study')
    await notification.finish()
    await expect(page).toHaveURL(fails ? '/study' : '/tasks?notice=1')
  })
}

test('历次报告立即显示，刷新失败时保留已有记录', async ({ page }) => {
  await withHistory(page)
  await page.goto('/study/nav-study?view=setup')
  await expect(button(page, '历次报告')).toBeEnabled()
  const reports = await holdResponse(page, runsUrl, {
    status: 503, json: { message: '报告列表刷新失败' },
  })
  await button(page, '历次报告').click()
  await reports.requested
  await expect(page).toHaveURL('/study/nav-study')
  await expect(page.getByRole('heading', { name: '历次报告' })).toBeVisible()
  await reports.finish()
  await expect(page.getByRole('alert')).toHaveText('报告列表刷新失败')
  await page.getByRole('button', { name: /已完成/ }).click()
  await expect(page).toHaveURL('/study/nav-study?run=nav-run')
  await expect(page.getByRole('heading', { name: '拆书报告' })).toBeVisible()
})

test('刷新历次报告期间可打开已有记录，迟到的空列表不会关闭当前记录', async ({ page }) => {
  await withHistory(page)
  await page.goto('/study/nav-study?view=setup')
  await expect(button(page, '历次报告')).toBeEnabled()
  const reports = await holdResponse(page, runsUrl, { json: { items: [], next_cursor: null } })
  await button(page, '历次报告').click()
  await reports.requested
  await page.getByRole('button', { name: /已完成/ }).click()
  const heading = page.getByRole('heading', { name: '拆书报告' })
  await expect(heading).toBeVisible()
  await reports.finish()
  await expect(page).toHaveURL('/study/nav-study?run=nav-run')
  await expect(heading).toBeVisible()
})

test('延迟历次报告返回后不触发文风离开确认或清空输入', async ({ page }) => {
  await withHistory(page)
  await page.goto('/study/nav-study?view=setup')
  await expect(button(page, '历次报告')).toBeEnabled()
  const history = await holdResponse(page, runsUrl)
  await button(page, '历次报告').click()
  await history.requested
  await page.getByRole('link', { name: 'AI 工具', exact: true }).click()
  await button(page, '文风管理').click()
  await page.getByText('手动添加文风').click()
  await page.getByLabel('写作方法').fill('短句收尾')
  const prompts: string[] = []
  page.on('dialog', (dialog) => {
    prompts.push(dialog.message())
    return dialog.dismiss()
  })
  await history.finish()
  expect(prompts).toEqual([])
  await expect(page).toHaveURL('/models?tab=styles')
  await expect(page.getByLabel('写作方法')).toHaveValue('短句收尾')
})

test('AI 工具按地址还原栏目，拒绝离开保留技能草稿', async ({ page }) => {
  await page.goto('/models')
  await button(page, '工作流').click()
  await expect(page).toHaveURL(/tab=workflows/)
  const home = page.getByRole('link', { name: 'AI 工具', exact: true })
  await home.click()
  await expect(page).toHaveURL(/\/models$/)
  await expect(page.getByRole('heading', { name: '模型管理' })).toBeVisible()
  await page.goBack()
  await expect(button(page, '工作流')).toHaveClass(/chosen/)
  await page.goForward()
  await expect(button(page, '模型管理')).toHaveClass(/chosen/)
  await button(page, '技能中心').click()
  await page.getByLabel('技能正文').fill('合成内容')
  page.once('dialog', (dialog) => dialog.dismiss())
  await home.click()
  await expect(page).toHaveURL(/tab=skills/)
  await expect(page.getByLabel('技能正文')).toHaveValue('合成内容')
})

test('文风草稿在重选 AI 工具和跨页时均可取消离开，保存后直接切换', async ({ page }) => {
  await page.route('**/api/v1/projects?*', (route) =>
    route.fulfill({ json: { items: [{ id: 'nav-book', title: '雾港' }], next_cursor: null } }),
  )
  await page.goto('/models?tab=styles')
  await page.getByText('手动添加文风').click()
  const method = page.getByLabel('写作方法')
  await method.fill('短句收尾')
  const home = page.getByRole('link', { name: 'AI 工具', exact: true })
  const prompts: string[] = []
  page.on('dialog', (dialog) => {
    prompts.push(dialog.message())
    return dialog.dismiss()
  })
  await home.click()
  await expect(page).toHaveURL('/models?tab=styles')
  await expect(method).toHaveValue('短句收尾')
  await method.clear()
  await page.getByLabel('适用场景').fill('收尾')
  await page.getByRole('link', { name: '创作资源' }).click()
  await expect(page).toHaveURL('/models?tab=styles')
  await expect(page.getByLabel('适用场景')).toHaveValue('收尾')
  expect(prompts).toHaveLength(2)
  await method.fill('短句收尾')
  await button(page, '保存待审核文风').click()
  await expect(method).toHaveValue('')
  await home.click()
  await expect(page).toHaveURL('/models')
  expect(prompts).toHaveLength(2)
})

test('模型连接草稿取消后退时保留，确认后退后再前进清空', async ({ page }) => {
  await page.goto('/models?tab=workflows')
  await button(page, '模型管理').click()
  const name = page.getByLabel('显示名称')
  await name.fill('本机验证')
  let confirmations = 0
  page.on('dialog', (dialog) => {
    confirmations++
    return confirmations === 1 ? dialog.dismiss() : dialog.accept()
  })
  await page.goBack()
  await expect(page).toHaveURL('/models?tab=connections')
  await expect(name).toHaveValue('本机验证')
  expect(confirmations).toBe(1)
  await page.goBack()
  await expect(button(page, '工作流')).toHaveClass(/chosen/)
  await page.goForward()
  await expect(name).toHaveValue('')
  expect(confirmations).toBe(2)
})

test('已有连接的模型名称与地址修改也受离开保护，恢复原值后直接切换', async ({ page }) => {
  const connection = { id: 'nav-connection', name: '合成连接', endpoint: 'https://example.org/v1', protocol: 'openai_compatible', profiles: [] }
  await page.route('**/api/v1/connections', (route) =>
    route.fulfill({ json: { items: [connection], next_cursor: null } }),
  )
  await page.goto('/models')
  const model = page.getByLabel('模型名称')
  await model.fill('local')
  page.once('dialog', (dialog) => dialog.dismiss())
  await button(page, '添加连接').click()
  await expect(model).toHaveValue('local')
  await model.clear()
  await button(page, '修改地址或密钥').click()
  const endpoint = page.getByLabel('新服务地址')
  await endpoint.fill('https://example.org/v2')
  page.once('dialog', (dialog) => dialog.dismiss())
  await button(page, '工作流').click()
  await expect(endpoint).toHaveValue('https://example.org/v2')
  await endpoint.fill(connection.endpoint)
  await button(page, '工作流').click()
  await expect(page).toHaveURL('/models?tab=workflows')
})

test('任务与通知按查询参数唯一选中', async ({ page }) => {
  await page.goto('/tasks?notice=1')
  const current = page.locator('.top .right a[aria-current]')
  await expect(current).toHaveCount(1)
  await expect(current).toHaveAttribute('aria-label', '通知')
  await page.getByRole('link', { name: '任务', exact: true }).click()
  await expect(current).toHaveAttribute('aria-label', '任务')
  await expect(page.locator('.tabs [aria-current]')).toHaveText('作品任务')
})

test('个人设置按账号记忆模式，共享设备只读本次会话选择', async ({ page }) => {
  await page.goto('/preferences')
  await page.getByLabel('导航布局').selectOption({ label: '顶部 + 左侧栏' })
  await expect(page.locator('.top nav')).toBeVisible()
  await page.route('**/api/v1/me', (r) =>
    r.fulfill({ json: { id: 'other', display_name: '乙', preferences: {} } }),
  )
  await page.reload()
  await expect(page.getByLabel('导航布局')).toHaveValue('side')
  await page.unroute('**/api/v1/me')
  await page.evaluate(() => localStorage.setItem('shared', '1'))
  await page.reload()
  await expect(page.getByLabel('导航布局')).toHaveValue('side')
  await page.evaluate(() => localStorage.setItem('shared', '0'))
  await page.reload()
  await expect(page.getByLabel('导航布局')).toHaveValue('mixed')
})

test('账号信息迟于路由返回时也能挂载当前栏目', async ({ page }) => {
  const account = await holdResponse(page, '**/api/v1/me')
  await page.goto('/models?tab=agents')
  await page.waitForFunction(() => history.state?.current === '/models?tab=agents')
  await account.finish()
  await expect(button(page, '智能体')).toHaveClass(/chosen/)
  await expect(page.getByRole('form', { name: '角色配置' })).toBeVisible()
})

test('窄屏直接打开工作流时主导航和当前栏目都在视口内', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await page.goto('/models?tab=workflows')
  const primary = page.getByRole('navigation', { name: '主导航' })
  await expect(primary.getByText('AI 工具')).toBeInViewport({ ratio: 1 })
  await expect(button(page, '工作流')).toBeInViewport({ ratio: 1 })
  await page.setViewportSize({ width: 1280, height: 800 })
  await button(page, '文风管理').click()
  await page.setViewportSize({ width: 390, height: 700 })
  await expect(button(page, '文风管理')).toBeInViewport({ ratio: 1 })
})

for (const width of [320, 390]) {
  for (const layout of ['全左侧栏', '顶部 + 左侧栏']) {
    test('窄屏跨页后退显示当前 AI 栏目 · ' + layout + ' · ' + width, async ({ page }) => {
      await page.setViewportSize({ width, height: 700 })
      await page.goto('/models?tab=styles')
      await button(page, '账号菜单').click()
      if (layout === '全左侧栏') {
        await page.getByRole('link', { name: '写作偏好' }).click()
        await expect(page).toHaveURL('/preferences')
      } else {
        await page.getByLabel('导航布局').selectOption({ label: layout })
        await page.getByRole('link', { name: '创作资源' }).click()
        await expect(page).toHaveURL('/library')
      }
      await page.goBack()
      await expect(button(page, '文风管理')).toBeInViewport({ ratio: 1 })
      await button(page, '工作流').click()
      await page.getByRole('link', { name: '创作资源' }).click()
      await expect(page).toHaveURL('/library')
      await page.goBack()
      await expect(button(page, '工作流')).toBeInViewport({ ratio: 1 })
    })
  }
}
