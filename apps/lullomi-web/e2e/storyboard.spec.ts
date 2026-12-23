import { test, expect, type Page } from '@playwright/test'
import { start, button, original } from './fixture'

async function inspect(p: Page, name: string) {
  expect(
    await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(1)
  if (process.env.LULLOMI_CAPTURE)
    await p.screenshot({ path: process.env.LULLOMI_CAPTURE + '/' + name + '.png', fullPage: true })
}

test('剧情线按大纲顺序回读，筛选剧情卡并解除误关联，保留锁定细纲', async ({ page: p }) => {
  await start(p)
  await original(p)
  await p.getByText('作品概览与资料').click()
  await button(p, '故事大纲').click()
  const d = p.getByRole('dialog')
  for (const [index, title] of ['旧信', '码头', '夜渡'].entries()) {
    await button(p, '新增').click()
    await d.getByLabel('名称', { exact: true }).fill(title)
    await d.getByLabel('关联章节').selectOption({ index: index + 1 })
    await d
      .getByLabel('内容', { exact: true })
      .fill(
        ['林渊从信封上认出父亲的笔迹。', '船工递来一张十七年前的船票。', '船上没有点灯，只有一声哨响。'][
          index
        ],
      )
    await button(p, '保存').click()
    await expect(d).toBeHidden()
  }
  await button(p, '锁定大纲').click()
  await expect(button(p, '解除锁定')).toBeVisible()
  await button(p, '剧情线').click()
  await button(p, '新建剧情线').click()
  await d.getByLabel('剧情线名称').fill('寻找父亲')
  await d.getByLabel('梗概').fill('旧船票的来历')
  await button(p, '保存剧情线').click()
  for (const title of ['夜渡', '旧信']) {
    await p.getByLabel('选择细纲').selectOption({ label: title })
    await button(p, '关联细纲').click()
    await expect(button(p, '查看细纲 ' + title)).toBeVisible()
  }
  await button(p, '编辑剧情线').click()
  await d.getByLabel('剧情线名称').fill('父亲的船票')
  await button(p, '保存剧情线').click()
  await expect(d).toBeHidden()
  await p.reload()
  await button(p, '剧情线').click()
  await expect(p.getByRole('heading', { name: '父亲的船票' })).toBeVisible()
  await expect(p.getByRole('button', { name: /^查看细纲/ })).toHaveText([/旧信/, /夜渡/])
  await inspect(p, 'plotline')
  // A tab switch during an outstanding read must not drop the next refresh.
  let release!: () => void
  const held = new Promise<void>((resolve) => { release = resolve })
  await p.route('**/plotlines?*',async route=>{await held;await route.continue()},{times:1})
  const request = p.waitForRequest(r=>r.url().includes('/plotlines?'))
  await button(p, '剧情卡片').click()
  await request
  await button(p, '剧情线').click()
  const refreshed = p.waitForRequest(r=>r.url().includes('/plotlines?'),{timeout:3500})
  release()
  await refreshed
  await expect(button(p,'关联细纲')).toBeVisible()
  await button(p, '剧情卡片').click()
  await inspect(p, 'cards')
  await p.getByLabel('按剧情线筛选').selectOption({ label: '父亲的船票' })
  await expect(p.getByRole('heading', { name: '码头' })).toHaveCount(0)
  await expect(p.getByRole('heading', { name: '夜渡' })).toBeVisible()
  await p.setViewportSize({ width: 390, height: 844 })
  await inspect(p, 'cards-mobile')
  await button(p, '剧情线').click()
  await inspect(p, 'plotline-mobile')
  p.once('dialog', (dialog) => dialog.accept())
  await button(p, '解除关联 夜渡').click()
  await expect(button(p, '查看细纲 夜渡')).toHaveCount(0)
  await button(p, '查看细纲 旧信').click()
  await button(p, '夜渡').click()
  await expect(button(p, '解除锁定')).toBeVisible()
})

test('工作流画布在手机上搜索节点、连线、缩放与重新布局', async ({ page: p }) => {
  await start(p)
  await p.goto('/models?tab=workflows')
  await button(p, '新建工作流').click()
  await p.getByLabel('流程名称').fill('夜渡校对')
  await inspect(p, 'canvas')
  await p.setViewportSize({ width: 390, height: 844 })
  await p.getByLabel('搜索节点').fill('审稿')
  await expect(button(p, '添加章纲策划')).toHaveCount(0)
  await button(p, '添加审稿').click()
  await p.getByLabel('前置节点').selectOption('writer')
  await button(p, '连接到当前节点').click()
  await button(p, '自动布局').click()
  await p.getByLabel('缩放比例').selectOption('60')
  await button(p, '检查连线').click()
  await expect(p.getByRole('status')).toContainText('4 个执行阶段')
  await inspect(p, 'canvas-mobile')
  await button(p, '保存版本').click()
  await expect(p.getByRole('heading', { name: '夜渡校对' })).toBeVisible()
})
