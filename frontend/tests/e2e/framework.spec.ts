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

test('sidebar collapse and Tabler theme settings update layout without losing unsaved input', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 950 })
  await page.goto('/#/reports/query')
  await expect(page.getByTestId('page-heading')).toBeVisible()
  await expect(page.locator('tbody tr', { hasText: 'SP-2026-0001' }).first()).toBeVisible()

  // Fill an unsaved input on the page and verify it survives sidebar collapse & theme changes.
  const search = page.getByRole('searchbox', { name: '全局样品搜索' })
  await search.fill('保留未提交样品')

  const collapseBtn = page.getByRole('button', { name: '折叠或展开侧栏' })
  await expect(collapseBtn).toBeVisible()
  await expect(collapseBtn).toHaveAttribute('aria-pressed', 'false')
  await collapseBtn.click()
  await expect(collapseBtn).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('body')).toHaveClass(/lims-sidebar-collapsed/)
  await collapseBtn.click()
  await expect(collapseBtn).toHaveAttribute('aria-pressed', 'false')

  await page.getByRole('button', { name: '打开主题设置' }).click()
  await expect(page.locator('#theme-settings-offcanvas')).toHaveClass(/\bshow\b/)
  await page.getByTestId('theme-mode-dark').click()
  await expect(page.locator('html')).toHaveAttribute('data-bs-theme', 'dark')
  await page.getByTestId('theme-colors-blue').click()
  await expect(page.locator('html')).toHaveAttribute('data-lims-primary', 'blue')
  await page.getByTestId('theme-sidebar-light').click()
  await expect(page.getByRole('complementary', { name: '主导航' })).toHaveAttribute('data-bs-theme', 'light')
  await page.getByTestId('theme-mode-light').click()
  await expect(page.locator('html')).toHaveAttribute('data-bs-theme', 'light')
  await page.getByRole('button', { name: '恢复默认' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-bs-theme', 'light')
  await page.getByRole('button', { name: '关闭主题设置' }).click()

  await expect(page.getByTestId('page-heading')).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
  await expect(search).toHaveValue('保留未提交样品')
})

test('notification dropdown stays on current route and keeps badge count stable', async ({ page }) => {
  await page.goto('/#/dashboard')
  const badge = page.getByTestId('notification-badge')
  const before = await badge.textContent()

  await page.getByRole('button', { name: '通知消息', exact: true }).click()
  const notificationMenu = page.locator('#notificationDropdown .dropdown-menu')
  await expect(notificationMenu).toBeVisible()
  await expect(notificationMenu).toContainText('通知消息')
  await expect(notificationMenu.getByRole('link')).toHaveCount(0)
  await expect(page).toHaveURL(/#\/dashboard$/)

  await page.keyboard.press('Escape')
  await expect(notificationMenu).toBeHidden()
  await expect(badge).toHaveText(before!)
})

test('scroll shadow, back-to-top, floating theme trigger and search suggestions work', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#/dashboard')

  await page.evaluate(() => {
    const spacer = document.createElement('div')
    spacer.id = 'e2e-scroll-spacer'
    spacer.style.height = '1800px'
    document.querySelector('main')?.appendChild(spacer)
  })

  await page.evaluate(() => window.scrollTo(0, 350))
  await expect(page.locator('#page-topbar')).toHaveClass(/shadow-sm/)
  await expect(page.locator('#back-to-top')).toBeVisible()

  await page.locator('#back-to-top').dispatchEvent('click')
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0)

  await page.getByRole('button', { name: '悬浮主题设置' }).click()
  await expect(page.locator('#theme-settings-offcanvas')).toHaveClass(/\bshow\b/)
  await page.getByRole('button', { name: '关闭主题设置' }).click()
  await expect(page.locator('#theme-settings-offcanvas')).not.toHaveClass(/\bshow\b/)

  // Search suggestions dropdown, navigation, recent history, empty state and Escape close
  const search = page.getByRole('searchbox', { name: '全局样品搜索' })
  await search.focus()
  await search.fill('SP')
  const dropdown = page.locator('#search-dropdown')
  await expect(dropdown).toBeVisible()
  const sampleLinks = dropdown.locator('a[href*="/commissions/query/samples/"]')
  await expect(sampleLinks).toHaveCount(4)
  await sampleLinks.first().click()
  await expect(page).toHaveURL(/commissions\/query\/samples\/SP-2026-0001/i)

  // Re-focus empty input to verify recent search term "SP" is remembered
  await search.fill('')
  await search.focus()
  await expect(dropdown.getByRole('button', { name: 'SP', exact: true })).toBeVisible()

  // Empty-result message & Escape dismissal
  await search.fill('不存在的关键词')
  await expect(dropdown).toContainText('暂无匹配样品')
  await search.press('Escape')
  await expect(dropdown).toHaveCount(0)
})
