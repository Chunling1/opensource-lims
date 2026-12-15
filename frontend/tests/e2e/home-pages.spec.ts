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

test('home routes, page headings, report query list, no legacy approval entry and header account navigation work', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#/')
  await expect(page).toHaveURL(/#\/dashboard$/)
  await expect(page.locator('#page-topbar')).toBeVisible()
  await expect(page.locator('a[href="#/approvals"]')).toHaveCount(0)

  await page.goto('/#/reports/query')
  await expect(page).toHaveURL(/#\/reports\/query$/)
  await expect(page.getByTestId('page-heading')).toBeVisible()
  await expect(page.getByRole('navigation', { name: '面包屑' })).toBeVisible()
  await expect(page.locator('tbody tr', { hasText: 'SP-2026-0001' }).first()).toBeVisible()
  await expect(page.getByText('暂时无法完成操作')).toHaveCount(0)

  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(page.getByTestId('page-heading')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true)
  }

  await page.setViewportSize({ width: 1440, height: 900 })
  await page.getByRole('button', { name: '用户菜单', exact: true }).click()
  await page.getByTestId('header-account-menu').getByRole('link', { name: '个人资料' }).click()
  await expect(page).toHaveURL(/#\/profile$/)

  await page.getByRole('button', { name: '用户菜单', exact: true }).click()
  await page.getByTestId('header-account-menu').getByRole('link', { name: '账号信息' }).click()
  await expect(page).toHaveURL(/#\/identity$/)
})

test('report query keeps plan filter across re-query', async ({ page }) => {
  const planRequests: unknown[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes('/api/reports/query')) {
      planRequests.push(request.postDataJSON()?.plans)
    }
  })

  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#/reports/query?planGroups=G1')
  await expect(page.locator('tbody tr', { hasText: 'SP-2026-0001' }).first()).toBeVisible()
  await expect.poll(() => planRequests.length).toBeGreaterThanOrEqual(1)
  const initialRequestCount = planRequests.length

  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => planRequests.length).toBeGreaterThan(initialRequestCount)

  await expect(page).toHaveURL(/#\/reports\/query\?.*planGroups=G1/)
  expect(planRequests.at(-1)).toMatchObject({ groupIds: ['G1'], planIds: [], excludedPlanIds: [] })
  await expect(page.getByLabel('已选检测方案')).toBeVisible()
})
