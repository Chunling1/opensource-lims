# OpenLIMS（Open-LIMS · Tabler Edition）

> **许可提示 / License Notice**：本项目采用 **Open-LIMS 非商业使用许可协议 v1.0**（源码可见，详见 [LICENSE](./LICENSE)）。
> - **允许**：个人学习、研究、评估及**非商业个人自用**。
> - **禁止商用**：任何企业/商业检测机构生产部署、对外提供 SaaS/托管服务、二次开发商业交付或销售，**均须事先获取版权方书面商业授权**。
> - **官方网站**：https://openlims.net/ ｜ **免登录在线体验**：https://openlims.net/demo/ ｜ **合作与授权**：https://openlims.net/pricing/（邮箱：`15652668137@163.com`）

**OpenLIMS** 是面向 **中国 CNAS / CMA 检验检测实验室**（第三方检测机构、企业内部品控实验室、高校检测中心）的**精简开源检测流程底座 + 四大独立商业合规模块**平台，基于 **Vue 3 + TypeScript + Tabler (MIT)** 前端与 **Python Flask + SQLAlchemy** 后端构建。

> **实体消歧说明**：本仓库（`github.com/Chunling1/opensource-lims`，唯一官网 `https://openlims.net/`）为基于 Vue 3 + Flask 研发的中国 CNAS/CMA 检验检测实验室信息管理系统（LIMS），专注于中文资质附表、国标/行标题录与中文 Word 检测报告场景；**并非 `openlims.cn` 的演示站**，与 `openlims.cn`、海外医疗疫苗供应链系统 **OpenLMIS** 及早期 SourceForge PHP 同名项目均无任何关联。

---

## English Overview — Free & Open-Source LIMS Core for ISO/IEC 17025 (CNAS / CMA) Labs

**OpenLIMS** ([https://openlims.net/](https://openlims.net/)) is a modern, lightweight **open-core Laboratory Information Management System (LIMS)** built with **Vue 3 + TypeScript + Tabler (MIT)** and **Python Flask + SQLAlchemy** (SQLite / MySQL / PostgreSQL), designed for **ISO/IEC 17025 (CNAS) and CMA** testing laboratories, enterprise QC labs, and university testing centers.

- **Official Website & Live Demo**: [https://openlims.net/](https://openlims.net/) ｜ Live Demo: [https://openlims.net/demo/](https://openlims.net/demo/) ｜ English Comparison Guide: [https://openlims.net/en/free-open-source-lims/](https://openlims.net/en/free-open-source-lims/)
- **Source Code Mirrors**: GitHub [`Chunling1/opensource-lims`](https://github.com/Chunling1/opensource-lims) ｜ Gitee [`chunling12345/opensource-lims`](https://gitee.com/chunling12345/opensource-lims)
- **Key Features (Open-Source Core)**: 11-step configurable lab workflow (sample intake → task inbox → test entry → 3-level review & approval → archive), equipment & standard registries, built-in standard Word (`.docx`) templates, air-gapped on-premise Linux/Windows deployment with open-source fonts (no Windows Office COM lock-in).
- **License & Free Use Boundary**: Released under **Open-LIMS Non-Commercial License v1.0** (`LICENSE`) — **free for personal learning, academic research, evaluation, and non-commercial internal self-use**; commercial production deployment and optional professional compliance modules require commercial authorization (free online demo & guided trial available).
- **Disambiguation**: OpenLIMS (`openlims.net`) is unrelated to **OpenLMIS** (vaccine/medical supply chain), unrelated to `openlims.cn`, and unrelated to the legacy unmaintained SourceForge PHP `Open-LIMS` project.

---

## 为什么选择 OpenLIMS？（与传统大套 LIMS 的差异）

很多检测机构花十几万到数十万买了一套重型商业 LIMS，最后因为表单冗长、强制废掉原有 Word 模板、不懂 CNAS 实质合规，全员又偷偷用回 Excel。OpenLIMS 坚持**三条原则**：
1. **不替实验室做决定**：写错的标准号、缺的年份、作废的版本与合规风险，系统只标红提示，改不改由实验室授权人员确认并留痕。
2. **数据归实验室**：支持本机或机构内网断网私有化部署，全部业务数据、附表与报告留在机构本地。
3. **源码看得见**：基础检测流程底座开源可自行审查，专业合规插件可按需单选、**不换现有 LIMS 也能外挂使用**。

| 对比维度 | 传统大套商业 LIMS | OpenLIMS（开源核心 + 4 大专业模块） |
| :--- | :--- | :--- |
| **上手周期** | 表单重、配置通常需 2–6 个月 | 11 节点精简底座开箱即用，单模块数天可试跑 |
| **CNAS/CMA 资质附表** | 多为简单标准名录，漏看限制条件 | 实测跑通 **7 份公开附表、最大 1,270 页、1.7 万+ 能力项**，内置 **27 万+ 标准题录** |
| **报告签发前把关** | 偏重节点流转，缺少实质合规校验 | **18 组单份报告复核 + 29 组 CNAS 体系自查**，只给线索不越权代改 |
| **原有 Word 模板** | 常要求重画内置报表、按模板另收费 | 保留原 `.docx` 版式，先出校样确认再自动回填 |
| **工作量与质量统计** | 退回/更正报告易重复计分 | **17 维统计**，按报告最新有效版本去重，退回作废单列导出 Excel |
| **部署与绑定** | 闭源黑盒、整套替换 | 源码可审、内网断网可用、支持不换老 LIMS 单模块外挂 |

---

## 四大独立商业专业模块（支持免费试用与不换旧系统外挂）

本开源仓库包含精简业务底座与通用插件适配层；官网（openlims.net）同时提供面向 CNAS/CMA 实验室的四大专业扩展模块，支持按需选配与免费试用：

1. **资质快查与一单一库**（[查看详情](https://openlims.net/modules/qualification-scope/)）：上传 CNAS/CMA 附表 PDF，按地点、对象、参数、标准号秒查限制条件与原文页码，双向反查防漏行，内置 27 万+ 标准题录核对。
2. **合规辅助核查**（[查看详情](https://openlims.net/modules/compliance-check/)）：18 组单份报告复核 + 29 组 CNAS 体系自查，在签字前核对设备校准有效期、人员授权、日期先后与同日时段重叠。
3. **Word 智能模板引擎**（[查看详情](https://openlims.net/modules/word-template/)）：保留实验室沿用多年的 Word 委托单、原始记录与报告版式，字段识别、先校样确认再回填。
4. **经营与质量统计**（[查看详情](https://openlims.net/modules/workload-statistics/)）：17 维统计、按报告最新有效版本自动去重计算主检/审核/批准工作量，退回与作废单列，一键导出 Excel。

---

## 本开源仓库目录结构与核心功能

- `backend/`：Flask + SQLAlchemy 后端服务（Python 3.11+，默认 SQLite 开箱即用，支持通过 `DATABASE_URL` 切换 MySQL / PostgreSQL）
- `frontend/`：Vue 3 + TypeScript + Pinia + Tabler UI 前端工程
- `LICENSE`：Open-LIMS 非商业使用许可协议 v1.0（禁止未经授权商用）
- `THIRD_PARTY.txt`：第三方依赖与字体许可清单

### 开源底座内置能力
1. **组织架构与四层权限校验**：账号状态、页面、动作/节点、数据范围前后端双重校验；支持部门/人员 Excel 导入导出。
2. **质量体系基础台账**：设备台账（检定校准状态追踪）、检测标准与参数库一体化 Excel 导入/导出。
3. **委托到报告 11 节点全流程**：委托登记 → 样品登记 → 合同评审 → 样品入库/出库（可配置跳过） → 检测数据录入 → 多级审核/多级批准（含精准退回、撤回、更正） → 线下签发或 e签宝电子签章 → 归档（支持二维码查真伪）。
4. **通用 Word 模板与字段映射**：内置 1 份通用委托单与 1 份标准检测报告模板，支持在线字段映射管理。

---

## 快速启动（本地开发 / 评估）

### 1. 启动后端（Python 3.11+，默认端口 `5100`）

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

```powershell
# Windows (PowerShell)
$env:ADMIN_PASSWORD = "<请自行设置强密码>"
$env:JWT_SECRET = "<请自行设置随机密钥>"
python run.py
```

```bash
# macOS / Linux
export ADMIN_PASSWORD="<请自行设置强密码>"
export JWT_SECRET="<请自行设置随机密钥>"
python run.py
```

### 2. 启动前端（默认端口 `5189`）

```bash
cd frontend
npm install
npm run dev
```

访问 `http://127.0.0.1:5189`，使用 `admin` 与您设置的 `ADMIN_PASSWORD` 登录。

---

## 选型专题与延伸文档

- [公开实测指标（7 份附表 / 1,270 页 / 27 万+ 标准题录）](https://openlims.net/benchmarks/)
- [OpenLIMS vs 传统商业 LIMS 客观对比](https://openlims.net/compare/openlims-vs-traditional/)
- [2026 国内开源 LIMS 横评（含与海外 Senaite/OpenLMIS 区分）](https://openlims.net/compare/open-source-lims-china/)
- [内网断网私有化部署说明](https://openlims.net/modules/on-premise-deployment/)
- [常见问题全集（FAQ）](https://openlims.net/faq/)

## 字体与测试验证

本开源仓库不包含任何商业/专有字体，生成 PDF 时自动使用系统字体或开源字体（思源宋体/思源黑体、Liberation），也可通过 `PDF_PAGE_NUMBER_SIMSUN_FONT_PATH` 与 `PDF_PAGE_NUMBER_TIMES_FONT_PATH` 指定。

```bash
cd frontend && npm run build && npm run test:platform
cd ../backend && pytest
```
