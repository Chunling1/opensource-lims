import type { Page } from '@playwright/test'

export const E2E_PROFILE = {
  account: 'e2e_admin',
  userName: '测试管理员',
  roleKey: 'admin',
  roleName: '系统管理员',
  homePath: '/dashboard',
  dataScope: {
    department: '综合检测部',
    scopeType: 'all',
    description: '全部检测部门数据权限',
  },
  permissions: [
    'dashboard.view',
    'entrust.registration.view',
    'entrust.contract_review.view',
    'entrust.query.view',
    'sample.inbound.view',
    'sample.outbound.view',
    'testing.data_entry.view',
    'report.view',
    'report.query.view',
    'report.review.view',
    'report.approval.view',
    'quality.view',
    'system.view',
    'notifications.view',
  ],
  actionPermissions: ['*'],
  personal: {
    phone: '13800000000',
    email: 'e2e@openlims.invalid',
    avatar: 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="%23206bc4"/></svg>',
    departmentName: '综合检测部',
    position: '质量负责人',
    jobTitle: '高级工程师',
    certificateNumber: 'CERT-E2E-001',
  },
  features: {
    fullPlatformAuthority: true,
    businessDataCorrection: false,
    businessReadOnly: false,
    deploymentRole: 'standard',
    environmentLabel: '开源标准版',
  },
  uiPreferences: {},
}

const MOCK_SAMPLES = [
  {
    id: 'sp-1',
    reportNo: 'SP-2026-0001',
    sampleNo: 'SP-2026-0001',
    code: 'SP-2026-0001',
    sampleName: '地表水样品A',
    sampleOrProjectName: '地表水样品A',
    name: '地表水样品A',
    client: '示例建设单位甲',
    entrustId: 1001,
    entrustNo: 'WT-2026-001',
    commissionCode: 'WT-2026-001',
    projectName: '示例市政监测项目A',
    handler: '张工',
    registrar: '测试管理员',
    owner: '李检',
    entrustDate: '2026-03-10',
    sampleRegisteredAt: '2026-03-10',
    testItems: 'pH值、溶解氧',
    schemeCode: 'PLAN-WATER-01',
    schemeName: '地表水常规检测方案',
    testCategory: '水质检测',
    reportCategory: '普通',
    quantity: 2,
    unit: '瓶',
    attachmentCount: 1,
    reportFormat: '电子',
    sign: '已签章',
    archiveState: '未归档',
    sampleRegState: '登记完成',
    status: '待样品入库',
    dataStatus: '待样品入库',
    sampleStatus: '待入库',
    workflowDates: { check: '2026-03-12', review: '2026-03-13', approval: '2026-03-14' },
  },
  {
    id: 'sp-2',
    reportNo: 'SP-2026-0002',
    sampleNo: 'SP-2026-0002',
    code: 'SP-2026-0002',
    sampleName: '建筑节能保温板',
    sampleOrProjectName: '建筑节能保温板',
    name: '建筑节能保温板',
    client: '示例建设单位乙',
    entrustId: 1002,
    entrustNo: 'WT-2026-002',
    commissionCode: 'WT-2026-002',
    projectName: '示例节能改造项目B',
    handler: '王工',
    registrar: '测试管理员',
    owner: '赵检',
    entrustDate: '2026-03-11',
    sampleRegisteredAt: '2026-03-11',
    testItems: '导热系数、压缩强度',
    schemeCode: 'PLAN-INSUL-01',
    schemeName: '保温材料物理性能方案',
    testCategory: '建筑节能',
    reportCategory: '普通',
    quantity: 3,
    unit: '块',
    attachmentCount: 0,
    reportFormat: '电子',
    sign: '未签章',
    archiveState: '未归档',
    sampleRegState: '登记完成',
    status: '检测录入中',
    dataStatus: '检测录入中',
    sampleStatus: '已领取',
    workflowDates: {},
  },
  {
    id: 'sp-3',
    reportNo: 'SP-2026-0003',
    sampleNo: 'SP-2026-0003',
    code: 'SP-2026-0003',
    sampleName: '通风阀门样品C',
    sampleOrProjectName: '通风阀门样品C',
    name: '通风阀门样品C',
    client: '示例建设单位丙',
    entrustId: 1003,
    entrustNo: 'WT-2026-003',
    commissionCode: 'WT-2026-003',
    projectName: '示例暖通工程项目C',
    handler: '陈工',
    registrar: '测试管理员',
    owner: '周检',
    entrustDate: '2026-03-12',
    sampleRegisteredAt: '2026-03-12',
    testItems: '漏风量、启闭性能',
    schemeCode: 'PLAN-HVAC-01',
    schemeName: '暖通阀门检测方案',
    testCategory: '暖通空调',
    reportCategory: '普通',
    quantity: 1,
    unit: '台',
    attachmentCount: 2,
    reportFormat: '电子',
    sign: '已签章',
    archiveState: '未归档',
    sampleRegState: '登记完成',
    status: '待审核',
    dataStatus: '待审核',
    sampleStatus: '已领取',
    workflowDates: { check: '2026-03-15' },
  },
  {
    id: 'sp-4',
    reportNo: 'SP-2026-0004',
    sampleNo: 'SP-2026-0004',
    code: 'SP-2026-0004',
    sampleName: '地表水样品D',
    sampleOrProjectName: '地表水样品D',
    name: '地表水样品D',
    client: '示例建设单位丁',
    entrustId: 1004,
    entrustNo: 'WT-2026-004',
    commissionCode: 'WT-2026-004',
    projectName: '示例水质巡检项目D',
    handler: '刘工',
    registrar: '测试管理员',
    owner: '吴检',
    entrustDate: '2026-03-13',
    sampleRegisteredAt: '2026-03-13',
    testItems: 'COD、氨氮',
    schemeCode: 'PLAN-WATER-01',
    schemeName: '地表水常规检测方案',
    testCategory: '水质检测',
    reportCategory: '普通',
    quantity: 2,
    unit: '瓶',
    attachmentCount: 1,
    reportFormat: '电子',
    sign: '签章完成',
    archiveState: '已归档',
    sampleRegState: '登记完成',
    status: '已归档',
    dataStatus: '已归档',
    sampleStatus: '已领取',
    workflowDates: { check: '2026-03-14', review: '2026-03-15', approval: '2026-03-16' },
  },
]

export async function installMockSession(page: Page, options: { strict?: boolean } = {}) {
  await page.addInitScript(() => {
    sessionStorage.setItem('lims-next.platform.token.v1', 'e2e-mock-token')
  })
  await page.route(url => url.pathname.startsWith('/api/'), async route => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.pathname

    if (path === '/api/auth/profile') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ code: 0, message: 'ok', data: E2E_PROFILE }),
      })
      return
    }
    if (path === '/api/auth/workbench') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          code: 0,
          message: 'ok',
          data: {
            pending: 1,
            overdue: 0,
            returned: 0,
            completedToday: 2,
            queues: [{ id: 'all', title: '全部待办', total: 1, to: '/reports/query' }],
            queue: 'all',
            items: [
              {
                id: 'SP-2026-0001',
                code: 'SP-2026-0001',
                reportCode: 'SP-2026-0001',
                name: '地表水样品A',
                plan: '地表水常规检测方案',
                inspector: '李检',
                due: '2026-03-20',
                status: '待样品入库',
                returned: false,
                overdue: false,
                to: '/reports/query',
                action: '查看',
              },
            ],
            total: 1,
            page: 1,
            pageSize: 10,
            urgent: [],
            recent: [],
            trend: [{ date: '2026-03-16', count: 2 }],
            workload: [{ name: '李检', count: 1 }],
            updatedAt: '2026-03-16T09:00:00+08:00',
          },
        }),
      })
      return
    }
    if (path === '/api/health') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ code: 0, message: 'ok', data: { status: 'up' } }),
      })
      return
    }
    if ((path === '/api/reports/query' || path === '/api/samples/query') && req.method() === 'POST') {
      let body: { keyword?: string; filters?: { keyword?: string } } = {}
      try { body = req.postDataJSON() || {} } catch { /* empty */ }
      const kw = String(body.keyword || body.filters?.keyword || '').trim().toLowerCase()
      const matched = kw
        ? MOCK_SAMPLES.filter(s => s.code.toLowerCase().includes(kw) || s.name.toLowerCase().includes(kw))
        : MOCK_SAMPLES
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          code: 0,
          message: 'ok',
          data: { rows: matched, items: matched, list: matched, total: matched.length, page: 1, pageSize: 10 },
        }),
      })
      return
    }
    if (/^\/api\/(samples|reports)\/[^/]+$/.test(path) && req.method() === 'GET') {
      const id = decodeURIComponent(path.split('/').pop() || '')
      const found = MOCK_SAMPLES.find(s => s.id === id || s.reportNo === id) || MOCK_SAMPLES[0]
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          code: 0,
          message: 'ok',
          data: { ...found, commissionName: '示例工程项目', version: 1 },
        }),
      })
      return
    }
    if (
      path === '/api/auth/ui-preferences' &&
      (req.method() === 'GET' || req.method() === 'PUT' || req.method() === 'POST')
    ) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ code: 0, message: 'ok', data: {} }),
      })
      return
    }
    if (
      req.method() === 'GET' &&
      (path.includes('/dashboard') ||
        path.includes('/reports') ||
        path.includes('/samples') ||
        path.includes('/commissions') ||
        path.includes('/entrust') ||
        path.includes('/test-plans') ||
        path.includes('/notifications') ||
        path.includes('/ui-preferences'))
    ) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ code: 0, message: 'ok', data: { items: [], list: [], total: 0, counts: {} } }),
      })
      return
    }

    const msg = `[mockSession] Unregistered API request: ${req.method()} ${path}`
    if (options.strict || req.method() !== 'GET') {
      await route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ code: 404, message: msg }) })
      return
    }
    console.warn(msg)
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 0, message: 'ok', data: { items: [], list: [], total: 0, counts: {} } }),
    })
  })
}
