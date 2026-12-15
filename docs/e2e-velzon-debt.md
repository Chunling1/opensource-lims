# E2E 测试 Velzon 历史技术债清单

> 对应《OpenLIMS-开源与付费分层产品化计划》与 R1/R1b 审查 M2/D3：目前仓库共有 **168 个 E2E 测试文件、585 个用例**，当前已完成迁移并可稳定运行的为 `framework.spec.ts`、`topbar.spec.ts`、`home-pages.spec.ts` 共 **3 个文件**。本清单记录其余仍依赖 Velzon 模板特性、旧版主题键（`lims.theme.v1`）或已废弃本地模拟服务的端到端测试文件，计划在 P1 末期按优先级逐个迁移或归档。

| 序号 | 测试文件（`frontend/tests/e2e/`） | 依赖的 Velzon / 旧版特性 | 建议处理方式 |
|---|---|---|---|
| 1 | `business.spec.ts` | 动态导入 `sampleService` / `limsService`，调用已禁用（直接抛 `FORBIDDEN`）的 `switchIdentity` | 改用 `helpers/mockSession.ts` 按真实角色接口模拟，移除旧版前端模拟服务依赖 |
| 2 | `customizer.spec.ts` | `theme-label-theme-galaxy` 等 Velzon 主题预设与 `lims.theme.v1` 选项 | 改写为验证 Tabler `ThemePanel` 的 6 组设置（`mode`/`colors`/`width`/`sidebar`/`preloader`/`user`）与 `lims.theme.v2` 持久化 |
| 3 | `layouts.spec.ts` | `data-sidebar-size`（`lg`/`md`/`sm`/`sm-hover`）、`data-layout-*`、`data-sidebar-user-show`、`data-theme-colors` | 改写为验证 Tabler 侧栏折叠（`lims-sidebar-collapsed`）、容器宽度（`container-xl`/`container-fluid`）与响应式抽屉 |
| 4 | `lims.spec.ts` | `[data-testid="theme-label-theme-*"]` Velzon 主题切换循环 | 移除 Velzon 主题枚举，改为 Tabler `mode`（light/dark）与 `colors`（default/green/purple/blue）切换回归 |
| 5 | `management-menu.spec.ts` | Velzon 侧栏菜单结构与历史演示路由断言 | 按当前 Tabler `AppSidebar` 导航分组与可访问名称重写 |
| 6 | `offcanvas-coordination.spec.ts` | Velzon 主题设置面板与历史抽屉联动选择器 | 改用 `#theme-settings-offcanvas` 与可访问名称断言 |
| 7 | `registration.spec.ts` | 历史委托登记全流程用例中混入的旧版模板选择器 | 拆分核心业务断言，改用 `getByRole`/`getByLabel` 定位 |
| 8 | `registration-sample-actions.spec.ts` | 历史样品操作按钮与旧版下拉/抽屉选择器 | 改用语义角色和 `data-testid` 定位 |
| 9 | `report-menu.spec.ts` | Velzon 报告菜单分组结构与旧版路由 | 按当前 `reportNavigation.ts` 与可访问名称重写 |
| 10 | `sample-inbound.spec.ts` | `lims.theme.v1`、`theme-label-preloader-*`、`data-preloader` 属性断言 | 改用 `lims.theme.v2` 与 `data-testid="theme-preloader-enable/disable"` |
| 11 | `startup-preloader.spec.ts` | `lims.theme.v1`、`theme-label-preloader-enable` | 改用 `lims.theme.v2` 与 `ThemePanel` 的 `theme-preloader-*` 按钮 |

## 路由与页面入口备注

- `/notifications`（通知中心页面）：当前路由配置下访问 `/#/notifications` 会直接重定向到工作台（`/#/dashboard`），通知中心页面目前没有独立入口；`topbar.spec.ts` 已按当前路由行为断言重定向结果，后续若重新开放通知中心入口需同步补回页面内容断言。
