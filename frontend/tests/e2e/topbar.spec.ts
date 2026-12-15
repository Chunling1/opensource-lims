import { test, expect } from '@playwright/test'
import { installMockSession } from './helpers/mockSession'

let pageErrors: string[] = []

test.beforeEach(async ({ page }) => {
  pageErrors = []
  page.on('pageerror', error => pageErrors.push(error.message))
  await installMockSession(page, { strict: true })
})

test.afterEach(async ({ page }) => {
  await expect(page.getByText('暂时无法完成操作')).toHaveCount(0)
  expect(pageErrors).toEqual([])
})

test('Tabler user menus, fullscreen, quick-apps header workbench link and sidebar user toggle work across theme changes', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto('/#/dashboard')

  const headerAccount = page.getByTestId('header-account-menu')
  const userBtn = page.getByRole('button', { name: '用户菜单', exact: true })
  const avatar = page.locator('#page-header-user-dropdown img')
  await expect(avatar).toBeVisible()
  await expect.poll(() => avatar.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true)

  const menu = headerAccount.locator('.dropdown-menu')
  await userBtn.click()
  await expect(menu).toBeVisible()
  await expect(menu.locator('.dropdown-header')).toContainText('欢迎')
  await expect(menu.getByRole('link', { name: '个人资料' })).toBeVisible()
  await expect(menu.getByRole('link', { name: '消息中心' })).toBeVisible()
  await expect(menu.getByRole('button', { name: '使用帮助' })).toBeVisible()
  await expect(menu.getByRole('button', { name: /设置/ })).toBeVisible()
  await expect(menu.getByRole('link', { name: '账号信息' })).toBeVisible()
  await expect(menu.getByRole('button', { name: '退出登录' })).toBeVisible()

  await menu.getByRole('button', { name: '使用帮助' }).click()
  await expect(page.locator('.modal.show')).toContainText('样品处理流程')
  await page.getByRole('button', { name: '关闭', exact: true }).click()
  await expect(page.locator('.modal.show')).toHaveCount(0)

  await userBtn.click()
  await page.keyboard.press('Escape')
  await expect(menu).toBeHidden()

  // Toggle sidebar user menu via ThemePanel
  await page.getByRole('button', { name: '打开主题设置' }).click()
  await expect(page.locator('#theme-settings-offcanvas')).toHaveClass(/\bshow\b/)
  await page.getByTestId('theme-user-show').click()
  await page.getByRole('button', { name: '关闭主题设置' }).click()

  const sidebarAccount = page.getByTestId('sidebar-account-menu')
  await expect(sidebarAccount).toBeVisible()
  await page.getByRole('button', { name: '侧栏用户菜单', exact: true }).click()
  await expect(sidebarAccount.locator('.dropdown-menu')).toBeVisible()
  await sidebarAccount.locator('.dropdown-menu').getByRole('button', { name: '使用帮助' }).click()
  await expect(page.locator('.modal.show')).toContainText('样品处理流程')
  await page.getByRole('button', { name: '关闭', exact: true }).click()

  await page.getByRole('button', { name: '打开主题设置' }).click()
  await page.getByTestId('theme-user-hide').click()
  await page.getByRole('button', { name: '关闭主题设置' }).click()
  await expect(sidebarAccount).toHaveCount(0)

  // Dark mode toggle
  await page.getByRole('button', { name: '切换明暗模式' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-bs-theme', 'dark')
  await page.getByRole('button', { name: '切换明暗模式' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-bs-theme', 'light')

  // Fullscreen enter & exit
  await page.getByRole('button', { name: '进入全屏' }).click()
  await expect.poll(() => page.evaluate(() => !!document.fullscreenElement)).toBe(true)
  await page.getByRole('button', { name: '退出全屏' }).click()
  await expect.poll(() => page.evaluate(() => !!document.fullscreenElement)).toBe(false)

  // Quick apps dropdown header "工作台" link navigates from a normal page (/profile) to /dashboard
  await page.goto('/#/profile')
  await expect(page).toHaveURL(/#\/profile$/)
  await expect(page.getByRole('region', { name: '个人资料' })).toBeVisible()
  await page.getByRole('button', { name: '快捷应用', exact: true }).click()
  const appsMenu = page.locator('[aria-labelledby="page-header-apps-dropdown"]')
  await expect(appsMenu).toBeVisible()
  const headerWorkbenchLink = appsMenu.getByRole('link', { name: '工作台', exact: true })
  await expect(headerWorkbenchLink).toBeVisible()
  await headerWorkbenchLink.click()
  await expect(page).toHaveURL(/#\/dashboard$/)

  // Notifications dropdown
  await page.getByRole('button', { name: '通知消息', exact: true }).click()
  const notificationMenu = page.locator('#notificationDropdown .dropdown-menu')
  await expect(notificationMenu).toBeVisible()
  await expect(notificationMenu).toContainText('通知消息')
  await expect(notificationMenu.getByRole('link')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(page.locator('#page-topbar .dropdown-menu.show')).toHaveCount(0)
})

test('快捷应用列表至少有 1 项，并且包含样品入库', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto('/#/dashboard')
  await page.getByRole('button', { name: '快捷应用', exact: true }).click()
  const appsMenu = page.locator('[aria-labelledby="page-header-apps-dropdown"]')
  await expect(appsMenu).toBeVisible()
  const shortcutLinks = appsMenu.locator('.dropdown-icon-item')
  expect(await shortcutLinks.count()).toBeGreaterThanOrEqual(1)
  const inboundShortcut = appsMenu.getByRole('link', { name: '样品入库', exact: true })
  await expect(inboundShortcut).toBeVisible()
  await inboundShortcut.click()
  await expect(page).toHaveURL(/#\/samples\/inbound$/)
})

test('mobile search submits sKeyword and mobile user menu fits viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#/dashboard')

  await page.getByRole('button', { name: '打开手机搜索' }).click()
  await page.getByRole('searchbox', { name: '手机样品搜索' }).fill('地表水')
  await page.getByRole('button', { name: '搜索样品', exact: true }).click()
  await expect(page).toHaveURL(/#\/commissions\/query\?scope=all&sKeyword=/)
  expect(decodeURIComponent(page.url())).toContain('sKeyword=地表水')

  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 })
    await page.getByRole('button', { name: '用户菜单', exact: true }).click()
    const userMenu = page.getByTestId('header-account-menu').locator('.dropdown-menu')
    await expect(userMenu).toBeVisible()
    const bounds = await userMenu.boundingBox()
    expect(bounds!.x).toBeGreaterThanOrEqual(0)
    expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(width + 1)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true)
    await page.keyboard.press('Escape')

    await page.getByRole('button', { name: '通知消息', exact: true }).click()
    const notifications = page.locator('#notificationDropdown .dropdown-menu')
    await expect(notifications).toBeVisible()
    await expect(notifications.getByRole('link')).toHaveCount(0)
    await page.keyboard.press('Escape')
  }
})

test('notification center route redirects to dashboard under current router config', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#/notifications')
  await expect(page).toHaveURL(/#\/dashboard$/)
})
