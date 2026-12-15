# 受控文档表单接入

用于把机构自选的本地文档服务接入现有委托登记和检测数据录入。扩展默认关闭。开源核心负责权限、单据取值、页面、审计与可选的报告附件操作。机构自行选择符合以下约定的服务，解析和存储由服务负责。

## 接入步骤

1. 给当前机构单独配置本机服务，在后端进程环境中设置 `DOCUMENT_FORMS_API_BASE_URL` 和 `DOCUMENT_FORMS_API_KEY`。地址必须使用 HTTP 或 HTTPS，主机限 localhost、127.0.0.1 或 ::1，不能携带凭据、查询项或片段。不要在前端、仓库或日志里保存密钥。此配置独立于原文档输出设置。
2. 重启后端并部署配套前端。用已登录会话访问 `GET /api/integrations/status`，确认 `data.documentForms.enabled` 和 `canManage`。这里表示配置及当前人的权限，实际可用性用一次列表请求验证。一套后端配置对应一个机构授权，不能由浏览器任意选择机构。
3. 管理员或有系统菜单和 `system.templates.manage` 权限的人员进入“系统管理 → 模板与字段映射 → 受控模板自动配表”。选择单据类型，上传空表，检查字段及留白图、下载校样、确认后启用。原占位符手工映射入口仍可使用。
4. 委托登记中勾选一张已保存的委托，或进入已领取报告的检测数据录入页。选择表单和样品，按本单补录，下载 DOCX 后用本地软件调版。回传前保存原业务变更并重新取得最新稿。核对稿可以取回，可编辑阶段的报告可另存到“其他附件”。签发、审批和正式正文按原流程办理。
5. 停用时移除上述配置并重启。服务端与核心端分别保留已产生的数据，按机构留存制度处理。

## 两段 HTTP 约定

页面使用现有登录和统一响应封装。以下路径均以 `/api/integrations/document-forms/` 开头，方法为 POST，载荷为 JSON。服务端只允许对应操作的输入字段。单文件上限 7 MiB，原件、脱敏成稿和回传稿采用 Base64。请求大小还应考虑两份文件的编码开销。

| 核心子路径 | 业务输入 | 期望结果 |
|---|---|---|
| admin/list | kind | 当前机构可选版本 items |
| admin/inspect | kind、name、contentBase64，可选 sampleBase64 | draftId、sha、catalog、slots、warnings、blocked、previous |
| admin/preview | draftId、changes 或 positions | 校样文件，位置图用于定位遗漏 |
| admin/publish | draftId、changes、confirmed | 版本 id、version、sha 和 fields |
| entry/list | 单据 | 版本列表，委托可另返回可见样品 |
| entry/open | 单据、versionId | fields、values、revision、copyId、accepted、notices，核心补入 context、contextStamp、writable |
| entry/save | 单据、versionId、revision、values | 只保存扩展项，返回 revision 和规范后的值 |
| entry/generate | 单据、versionId、revision、contextStamp，可选 compact | 当前下载文件与 copyId |
| entry/check | 单据、versionId、revision、copyId、contentBase64 | same、accepted、flags、count、diff，可选 layoutDraft |
| entry/accepted | 单据、versionId、revision、copyId | 当前通过校核的文件 |
| entry/attach | 报告、versionId、revision、copyId | 核心自行取回已通过稿，返回附件标识和是否复用 |

单据由 `kind`、`number` 和可选的 `sampleReportNo` 指定，类型为 `entrust` 或 `report`。样品只允许在委托下选择。客户端不能指定业务上下文、机构、操作者或附件路径。

核心用服务器凭据发送 `Authorization: Bearer <机构授权>`，转发至服务的 `POST /api/v1/document-forms/<操作名>`。不含 admin 和 entry 前缀。服务接收操作者 actor 以及核心计算的单据引用 record。服务返回 JSON 对象，核心负责外层 code、message、data。attach 是核心本地操作，调用服务的 accepted，不转发附件上传内容。当前源代码、类型和回归示例分别见 [路由](../backend/app/blueprints/document_forms.py)、[前端结构](../frontend/src/platformUi/documentForms/api.ts) 和 [后端合同测试](../backend/tests/test_document_forms.py)。

### 服务实现要点

- 位置使用稳定的 id。来源有 standard、extra、review、locked、ignore。标准项仅能选择核心公布的业务键。新增项支持 text、number、date、choice、multi，多选以有序字符串数组的 JSON 文本提交。changes 以位置 id 为键，未修改的项可省略。列配置范围由 columnGroup 指定。明细 group 区分行，rowSet 允许空行。
- 提供方保存受控原件、发布规则和版本，按机构、record、kind、版本隔离录入值。版本切换须保留历史记录。保存使用 revision 做并发检查。每次生成锁定 copyId，校核和取回时验证最新业务值。冲突返回 409，不能静默覆盖。
- 文件对象包含 contentBase64 和小写 SHA-256 摘要 sha256。生成及取回还需 versionId 和 copyId。校核失败时可提供同一批次的 layoutDraft，其 paragraphs 为迁移段落数。该建议稿只供下载复核，需重新上传。count 只统计文字差异，flags 也能单独否决。
- 委托需要登记权限，关联样品还需样品登记权限。报告需数据录入及附件权限、单据范围和流程步骤匹配。锁定阶段禁止保存、生成、校核写入及附加。已锁报告另需报告下载权限。模板管理权不会扩大业务数据范围。
- 扩展没有改写核心表结构。新增字段属于指定模板版本及单据，不能直接当作项目主数据、合规判定依据或跨版本统计指标。兼容验证还应检查另存后的分页、图形、勾选、字体及遮挡。

## 回归

在后端开发环境运行 `python -m pytest tests/test_document_forms.py`。前端安装依赖后运行 `node ./node_modules/vitest/vitest.mjs run --config vitest.ui.config.ts src/platformUi/documentForms` 和 `npm run build`。另对实际提供方进行一次版本发布、两张不同业务单、错单回传、过期下载、权限和重启验证。使用隔离数据库和模拟单据。
