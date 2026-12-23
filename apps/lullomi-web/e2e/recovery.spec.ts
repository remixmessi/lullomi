import { expect, test, type Page } from '@playwright/test'
import { button } from './fixture'

const field = (p: Page, name: string) => p.getByLabel(name, { exact: true })
const heading = (p: Page, name: string) => p.getByRole('heading', { name, exact: true })
async function capture(p: Page, key: string) {
  await expect
    .poll(() => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    .toBeTruthy()
  if (process.env.LULLOMI_CAPTURE)
    await p.screenshot({ path: process.env.LULLOMI_CAPTURE + '/' + key + '.png', fullPage: true })
}
async function policy(p: Page, mode: string, verify: boolean, mail: boolean) {
  await p.route('**/auth/options', (r) =>
    r.fulfill({ json: { registration_mode: mode, verify_email: verify, mail_reset: mail } }),
  )
  await p.goto('/')
}
async function password(p: Page, value: string) {
  await field(p, '新密码').fill(value)
  await field(p, '再次输入新密码').fill(value)
}

test('无邮箱注册需确认密码与保存恢复码，找回时核对用户名，再登录', async ({ page: p }) => {
  const username = 'recovery_' + crypto.randomUUID().slice(0, 8),
    first = crypto.randomUUID(),
    next = crypto.randomUUID()
  await p.goto('/')
  await button(p, '注册账号').click()
  await expect(heading(p, '用用户名注册')).toBeVisible()
  await capture(p, 'registration')
  await field(p, '用户名').fill(username)
  await field(p, '密码').fill(first)
  await field(p, '确认密码').fill(next)
  await button(p, '创建账号').click()
  await expect(p.getByRole('alert')).toContainText('两次输入的密码不一致')
  await field(p, '确认密码').fill(first)
  await button(p, '创建账号').click()
  await expect(heading(p, '保存一次性恢复码')).toBeVisible()
  const token = await p.locator('code').innerText()
  await expect(button(p, '前往登录')).toBeDisabled()
  await field(p, '我已单独保存恢复码').check()
  await button(p, '前往登录').click()
  await button(p, '忘记密码？').click()
  await expect(heading(p, '使用恢复码找回')).toBeVisible()
  await expect(button(p, '发送重置邮件')).toHaveCount(0)
  await p.setViewportSize({ width: 390, height: 844 })
  await capture(p, 'recovery-mobile')
  await field(p, '用户名').fill('unrelated')
  await field(p, '恢复码').fill(token)
  await password(p, next)
  await button(p, '重置密码并返回登录').click()
  await expect(p.getByRole('alert')).toContainText('用户名和恢复码')
  await field(p, '用户名').fill(username)
  await button(p, '重置密码并返回登录').click()
  await expect(p.getByRole('status')).toContainText('密码已修改')
  await expect(field(p, '密码')).toHaveValue('')
  await expect(field(p, '用户名或邮箱')).toHaveValue(username)
  await field(p, '密码').fill(next)
  await button(p, '登录').click()
  await expect(p.getByText('从一本书开始')).toBeVisible()
})

test('邀请注册后按回执验证，重发与邮件重置各自提交，换方式清空输入', async ({ page: p }) => {
  const purposes: string[] = []
  let count = 0,
    reset = false,
    invited = false
  const email = 'reader@example.invalid'
  await p.route('**/auth/register', (r) => {
    const data = r.request().postDataJSON()
    invited = data.email === email && !!data.invite_code && data.username === 'book_author'
    return r.fulfill({
      status: 201,
      json: { id: crypto.randomUUID(), verify_email: true, recovery_code: crypto.randomUUID() },
    })
  })
  await p.route('**/auth/recovery', (r) => {
    const data = r.request().postDataJSON()
    if (data.email === email) purposes.push(data.purpose)
    return r.fulfill({ json: { ok: true } })
  })
  await p.route('**/auth/verify', (r) =>
    ++count === 1
      ? r.fulfill({ status: 422, json: { code: 'invalid_input' } })
      : r.fulfill({ json: { ok: true } }),
  )
  await p.route('**/auth/reset', (r) => {
    const data = r.request().postDataJSON()
    reset = data.method === 'email' && !!data.token && !data.username
    return r.fulfill({ json: { ok: true } })
  })
  await policy(p, 'invite', true, true)
  await button(p, '注册账号').click()
  await expect(heading(p, '凭邀请码注册')).toBeVisible()
  await capture(p, 'registration-invite')
  await field(p, '邀请码').fill(crypto.randomUUID())
  await field(p, '用户名').fill('book_author')
  await field(p, '邮箱').fill(email)
  const pass = crypto.randomUUID()
  await field(p, '密码').fill(pass)
  await field(p, '确认密码').fill(pass)
  await button(p, '兑换并创建账号').click()
  await field(p, '我已单独保存恢复码').check()
  expect(invited).toBeTruthy()
  await button(p, '前往验证邮箱').click()
  await expect(field(p, '邮箱')).toHaveValue(email)
  await field(p, '邮件验证码').fill(crypto.randomUUID())
  await button(p, '验证邮箱').click()
  await expect(p.getByRole('alert')).toContainText('验证码')
  await button(p, '重新发送验证邮件').click()
  await expect(p.getByRole('status')).toContainText('查收')
  await expect(field(p, '邮件验证码')).toHaveValue('')
  await capture(p, 'verify-email')
  await field(p, '邮件验证码').fill(crypto.randomUUID())
  await button(p, '验证邮箱').click()
  await button(p, '忘记密码？').click()
  await expect(heading(p, '找回密码')).toBeVisible()
  await capture(p, 'forgot-email')
  await field(p, '邮箱').fill(email)
  await button(p, '发送重置邮件').click()
  await expect(heading(p, '重置密码')).toBeVisible()
  await field(p, '邮件重置码').fill(crypto.randomUUID())
  await password(p, pass)
  await button(p, '使用恢复码').click()
  await expect(field(p, '恢复码')).toHaveValue('')
  await expect(field(p, '新密码')).toHaveValue('')
  await button(p, '通过邮箱找回').click()
  await button(p, '已有邮件重置码').click()
  await expect(field(p, '邮件重置码')).toHaveValue('')
  await capture(p, 'reset-email')
  await field(p, '邮件重置码').fill(crypto.randomUUID())
  await password(p, pass)
  await field(p, '再次输入新密码').fill(crypto.randomUUID())
  await button(p, '保存并返回登录').click()
  await expect(p.getByRole('alert')).toContainText('两次输入的密码不一致')
  expect(reset).toBeFalsy()
  await field(p, '再次输入新密码').fill(pass)
  await button(p, '保存并返回登录').click()
  await expect(p.getByRole('status')).toContainText('密码已修改')
  expect(purposes).toEqual(['verify_email', 'reset_password'])
  expect(reset).toBeTruthy()
})

test('关闭注册仍能登录和找回，邮件找回独立于验证开关', async ({ page: p }) => {
  await policy(p, 'closed', false, true)
  await expect(button(p, '注册账号')).toHaveCount(0)
  await expect(button(p, '验证邮箱')).toHaveCount(0)
  await button(p, '本站已关闭注册').click()
  await expect(heading(p, '本站已关闭注册')).toBeVisible()
  await button(p, '使用一次性恢复码').click()
  await button(p, '返回登录').click()
  await button(p, '忘记密码？').click()
  await expect(button(p, '发送重置邮件')).toBeVisible()
  await button(p, '返回登录').click()
  await expect(button(p, '登录')).toBeVisible()
})

test('邮箱注册按服务端回执继续，切回登录清空密码，共享设备取消保持登录', async ({ page: p }) => {
  await policy(p, 'open', true, false)
  await field(p, '保持登录').check()
  await field(p, '共享设备').check()
  await expect(field(p, '保持登录')).not.toBeChecked()
  await expect(field(p, '保持登录')).toBeDisabled()
  await button(p, '注册账号').click()
  await capture(p, 'registration-email')
  await field(p, '密码').fill(crypto.randomUUID())
  await button(p, '返回登录').click()
  await expect(field(p, '密码')).toHaveValue('')
  await button(p, '忘记密码？').click()
  await expect(heading(p, '使用恢复码找回')).toBeVisible()
  await button(p, '返回登录').click()
  await p.route('**/auth/register', (r) =>
    r.fulfill({
      status: 201,
      json: { id: crypto.randomUUID(), verify_email: false, recovery_code: crypto.randomUUID() },
    }),
  )
  await button(p, '注册账号').click()
  await field(p, '用户名').fill('writer')
  await field(p, '邮箱').fill('reader@example.invalid')
  const pass = crypto.randomUUID()
  await field(p, '密码').fill(pass)
  await field(p, '确认密码').fill(pass)
  await button(p, '注册并验证邮箱').click()
  await field(p, '我已单独保存恢复码').check()
  await button(p, '前往登录').click()
  await expect(button(p, '登录')).toBeVisible()
})
