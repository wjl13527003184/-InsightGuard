# 智鉴舆

**AI 增强型舆情分析与处置平台**

面向校园与单位的负面舆情监测、分析、预警和闭环处置平台。系统以“只让负面词入库”为核心过滤策略，
将多平台数据采集、AI 风险识别与评分、分级预警、值班派单、任务处置、归档复盘和报表输出串联为一条完整工作流。

Gitee：<https://gitee.com/risetto/yuqingfenxi> · GitHub：<https://github.com/wjl13527003184/-InsightGuard>

## 项目概览

- **Vue + FastAPI + MySQL 架构**：Vue 3 / TypeScript / Element Plus 管理端通过 `/api/v1` 调用 FastAPI，
  SQLAlchemy 管理 MySQL 8 业务数据；接口统一返回 `{code, message, data, traceId}`。
- **多平台数据采集**：内置 B站、贴吧、百度资讯、微博、微信公众号与可选知乎采集适配器，同时支持 Excel/CSV
  导入和模拟数据；APScheduler 按槽位调度，失败时优雅降级，不阻塞主链路。
- **AI 风险识别和评分**：基于主体词、负面词、否定抑制、传播热度等规则进行识别与 0–100 风险评分，
  DeepSeek 可用于语义复核和摘要增强；LLM 不可用时自动回落到 `rule-fallback` 规则模式。
- **任务处理和预警流程**：风险分达到阈值后生成分级预警，经过静默期去重、值班轮询与兜底接警、派单、
  状态流转、时间线追踪和归档，形成可审计的处置闭环。
- **前后端完整交互**：前端按权限码渲染菜单和按钮，后端同步执行 RBAC；导入、聚类、向量化和报表等耗时操作
  采用异步任务并提供进度查询、失败重跑与操作审计。

## 系统架构

```text
Vue 3 + TypeScript + Element Plus
              │  HTTP /api/v1
              ▼
       FastAPI + JWT + RBAC
       ├─ 采集适配器 / 导入 / 任务调度
       ├─ 负面词匹配 / AI 评分 / 聚类 / 检索
       ├─ 分级预警 / 值班 / 派单 / 归档
       └─ 统计报表 / 审计日志
              │
              ▼
          MySQL 8
```

多平台采集、AI 复核、异步任务和预警处置的主要链路如下：

```text
公开数据源 / 文件导入
        ↓
主体词 + 负面词匹配与去重
        ↓
规则评分 + AI 风险复核（失败自动降级）
        ↓
分级预警 → 值班接警 → 派单处置 → 时间线追踪 → 归档复盘
```

## 界面预览

| 数据看板 | 舆情监控与风险判定 |
| --- | --- |
| ![数据看板](docs/images/dashboard.png) | ![舆情监控列表](docs/images/monitor-list.png) |

| AI 分析与热点聚类 | 分级预警与值班兜底 |
| --- | --- |
| ![AI 分析详情](docs/images/ai-analysis.png) | ![预警中心](docs/images/alert-center.png) |

| 任务处置与时间线 | FastAPI 前后端接口契约 |
| --- | --- |
| ![任务处置](docs/images/task-workflow.png) | ![FastAPI 接口文档](docs/images/api-docs.png) |

## 文档与参考

- 规约文档：`specs/yuqing-analysis-platform.specs.md`（**v1.36**，已生效，变更历史见规约第 11 节）
- 结构化提示词（过程产物）：`specs/_structured-prompt-draft.md`
- 项目口述稿（STAR 版）：`docs/舆情分析概述.md`
- 项目质量检查报告：`project-check-report.md`
- 参考材料（非运行依赖）：`docs/舆情监控系统-完整说明书.pdf`、`docs/校园舆情分析工作流.png`、
  `docs/校园舆情分析平台PPT.pptx`、`docs/legacy-langgraph/舆情监控工作流V2.py`

> 当前演示库主题为「**广东白云学院**」（见规约 v1.6）：主体词、负面词与来源字典由
> `backend/scripts/seed_baiyun_keywords.py` 幂等写入，并停用 `init_db.py` 预置的深大演示主体词。

---

## 1. 技术栈

| 层 | 技术 |
| --- | --- |
| 后端 | Python 3.11+ / FastAPI / SQLAlchemy 2.x / Pydantic v2 / PyMySQL / APScheduler / PyJWT + bcrypt |
| 前端 | Vue 3 / Vite / TypeScript / Element Plus / Pinia / Vue Router / ECharts（按需引入） |
| 数据库 | MySQL 8（`127.0.0.1:3306`，`root` / `123456`，库名 `yuqingfenxi`，utf8mb4） |
| AI | 规则引擎（jieba 分词 + 词典权重 + 传播热度）+ DeepSeek 增强，可自动降级 |
| 语义检索 | 本地 `bge-small-zh`（可选依赖）或零依赖哈希向量兜底 |
| 报表 | openpyxl（xlsx）/ pandas（csv）/ reportlab（pdf，内置中文字体） |
| 测试 | pytest + FastAPI TestClient |

依赖均以精确版本锁定，见 `backend/requirements.txt`；`sentence-transformers` / `faiss-cpu` /
`langchain-deepseek` 为注释掉的可选依赖，缺失时自动降级。

---

## 2. 快速开始

### 2.1 初始化数据库

```bash
cd backend
python -m pip install -r requirements.txt          # 首次安装依赖
python scripts/init_db.py                          # 建库 + 建表 + 种子数据（幂等）
python -m alembic stamp 0001_baseline              # 已有库：打上迁移版本基线（不动表结构）
python scripts/init_db.py --with-demo 300          # 可选：同时生成 300 条演示舆情
python scripts/seed_baiyun_keywords.py             # 可选：切换为「广东白云学院」主题词与来源字典
```

建表演进两条路径（v1.35 起）：

| 场景 | 做法 |
| --- | --- |
| 全新演示环境 | `init_db.py` 建全部表 + 种子，再 `alembic stamp 0001_baseline` 记录版本 |
| 已有库升级 | `python -m alembic upgrade head`（只执行尚未应用的 revision） |

> **数据库变更规则**：任何表结构改动都必须新增一个 revision
> （`python -m alembic revision -m "add xxx column"`），不再手写 `migrate_*.py`。
> 提交前用 `python -m alembic check` 自检「模型与库是否漂移」——
> 输出 `No new upgrade operations detected.` 才算一致。
> 注意 `alembic.ini` 必须保持纯 ASCII（Windows 下 configparser 按 GBK 读取）。

### 2.2 启动后端

```bash
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- 接口文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/health>

Windows 可双击项目根目录 `start-backend.cmd`（自动检测并补装依赖后启动）。

可选：复制 `backend/.env.example` 为 `backend/.env`，配置 `DEEPSEEK_API_KEY`、SMTP、预警阈值等。

### 2.3 启动前端

```bash
cd frontend
npm install
npm run dev            # http://127.0.0.1:5173 （已配置 /api 代理到 8000）
```

Windows 可双击项目根目录 `start-frontend.cmd`（首次运行自动 `npm install`）。

生产构建：`npm run build`（可用 `npm run type-check` 做 `vue-tsc` 类型检查），产物在 `frontend/dist`。
后端启动时会自动挂载该目录，可直接以 8000 端口访问整套系统。

> ⚠️ **8000 端口托管的是构建产物，不是源码**：改动 `frontend/src` 后，5173（dev server）会实时生效，
> 但 8000 仍是旧的 `dist`。要在 8000 看到最新界面，需重新执行 `npm --prefix frontend run build`
> 并在浏览器强制刷新（Ctrl+F5）以免命中旧缓存。

### 2.4 一键启动顺序（`启动.txt`）

```bash
python -m pip install -r backend/requirements.txt
python backend/scripts/init_db.py --with-demo 300
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000   # 或双击 start-backend.cmd
npm --prefix frontend install && npm --prefix frontend run dev  # 或双击 start-frontend.cmd
```

### 2.5 默认账号（密码均取自 `DEMO_SEED_PASSWORD`，默认 `admin123`）

| 账号 | 角色（角色码） | 主要能力 |
| --- | --- | --- |
| `admin` | 超级管理员（`super_admin`） | 全部功能，含系统管理、用户/角色/配置、日志审计 |
| `analyst` | 舆情分析员（`analyst`） | 分析、聚类、检索、报表生成与导出、导入与造数 |
| `operator` | 处置/值班人员（`operator`） | 我的待办、工单流转与归档、预警确认、误报标记 |
| `viewer` | 只读访客（`viewer`） | 看板、监控列表、分析详情、预警与报表只读查看 |

> 首次登录后请在「个人中心」修改密码。非 dev 环境下 `DEMO_SEED_PASSWORD` 与 `DB_PASSWORD`、
> `SECRET_KEY` 若仍为弱口令/占位值，应用会在启动期直接报错退出。
>
> **登录验证码（v1.20）**：登录页需输入服务端生成的 4 位图形验证码（默认 120 秒内有效、校验通过即作废、
> 单张错误 5 次作废）。看不清点击图片换一张；登录失败后会自动换一张。验证码由 `GET /api/v1/auth/captcha`
> 发放（返回 `captchaId` + PNG data URI），答案不下发；获取接口按 IP（10 次/分钟）与账号（6 次/分钟）限流。

---

## 3. 目录结构

```
yuqingfenxi-demo/
├── specs/                                   # SDD 规约（需求、数据模型、接口契约、验收标准、任务拆解、附录）
├── backend/
│   ├── app/
│   │   ├── core/          # 配置、日志(traceId)、常量、错误码、统一响应、安全、时区、依赖与 RBAC
│   │   ├── db/            # 引擎与会话、声明基类与通用字段
│   │   ├── models/        # 33 张业务表 + 2 张关联表：系统/关键词/舆情/预警派单/任务统计
│   │   ├── services/      # 25 个服务：匹配、打分、分析、采集、预警、派单、聚类、传播、看板、报表、检索、AI、审计…
│   │   │   └── adapters/  # 采集适配器：base + baidu_news / bilibili / tieba / weibo / wechat / zhihu（公开搜索结果，优雅降级）
│   │   ├── api/v1/        # 12 个路由模块（前缀 /api/v1，统一响应体）+ router.py 聚合器
│   │   ├── tasks/         # 线程池（executor）与定时任务调度（scheduler）
│   │   └── main.py        # 应用入口：统一异常、traceId、静态资源托管
│   ├── scripts/           # 9 个初始化 / 运维 / 造数脚本（见第 5 节）
│   ├── tests/             # 5 个测试文件（单元 + 端到端）
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── api/           # Axios 封装（request.ts）+ 全部接口（index.ts，与规约第 6 章一一对应）
│       ├── components/    # 8 个：StatCard / ChartCard / RiskTags / StatusTag / PagerBar / 传播图谱 / 详情抽屉 / AI 问答
│       ├── composables/   # useEcharts / usePagedList / usePlatformOptions
│       ├── config/        # menu.ts（与规约附录 12.1 菜单树一一对应，按权限码渲染）
│       ├── layouts/       # DefaultLayout（响应式主布局：侧边栏 + 消息 + 主题）
│       ├── router/        # 路由与权限守卫
│       ├── stores/        # user（用户与权限）、app（应用偏好）
│       ├── styles/        # 全局样式与暗色主题变量
│       ├── utils/         # 字典配色、图表配置、格式化、常量
│       └── views/         # 12 个页面 + system/ 8 个页面（见第 4 节）
├── docs/                  # 交付与参考材料（说明书 PDF / PPT / 流程图 / 口述稿）
│   └── legacy-langgraph/  # 早期 LangGraph 教学脚本（非运行依赖，仅作参考）
├── specs/                 # 需求规约（唯一需求来源）
├── start-backend.cmd / start-frontend.cmd   # Windows 一键启动
└── 启动.txt / project-check-report.md
```

> 根目录只保留代码、规约、启动脚本与检查报告；交付物与遗留演示统一收在 `docs/`，
> 避免工具链把根目录误判为多工程仓库。

---

## 4. 功能对照

### 4.1 六大界面模块（与 `frontend/src/config/menu.ts` 一致）

| 模块 | 页面 | 关键能力 |
| --- | --- | --- |
| 数据看板 | `DashboardView` | 趋势折线（7/30 天）、情绪指数仪表盘、热度榜 Top5、概览卡片、来源分布、最近舆情、快捷 AI 问答、30 秒轮询 |
| 监控列表 | `MonitorListView` / `MyTodoView` / `ArchiveView` / `RecycleView` | 多条件筛选 + 游标分页、批量派单/忽略/归档/误报/删除、导入与造数、**采集管理（适配器自动采集开关 / 立即采集 / 上次运行状态）**、明细导出、我的待办、归档中心、回收站 |
| 分析详情 | `AnalysisView` / `SearchView` | 情感与等级分布、话题聚类（异步任务 + 进度）、传播图谱与 KOL、向量化状态、关键词 + 语义检索（检索中心） |
| 预警中心 | `AlertCenterView` | 预警列表与确认、分级规则编辑、值班表、通道连通性测试、发送记录与失败重试 |
| 报表中心 | `ReportCenterView` | 日报/周报/自定义区间/明细导出，xlsx / csv / pdf（中文字体已内置），异步任务与失败重跑 |
| 系统管理 | `system/*`（8 页） | 关键词设置（主体词/负面词/组合规则/白名单/AI 推荐）、模型与灵敏度、**模型配置**、通知通道、用户管理、角色权限矩阵、操作日志审计、系统参数 |

> 另含 `LoginView` / `ForbiddenView` / `ProfileView`（登录、403、个人中心）。

### 4.2 核心机制

- **只让负面词入库**：jieba 按词匹配（避免「坑」命中「坑位」）+ 同句或 30 字窗口 + 否定抑制（「不难吃」不入库）+ **疑问句抑制（「…吗/请问/求助」等提问帖不算负面断言）** + 白名单豁免；灵敏度 1/2/3 控制触发阈值。
- **统计口径唯一**：「未软删除 且 非误报 且 未被审核冻结（`moderation_conclusion <> 'block'`）」；
  口径只在 `backend/app/services/stats.py` 实现。误报会撤回其已产生的预警记录并进入反馈池供调优。
- **风险分与等级唯一口径（规约附录 12.3）**：`0-49 轻微抱怨（不预警，仅入库/看板）/ 50-69 明显投诉（低档）/ 70-89 明显投诉（中档）/ 90-100 重大危机（高档）`。
- **分级预警**：区间左闭右开、最高档闭区间；同事件 30 分钟静默期（唯一索引原子去重），静默期内等级升高允许补发一次；值班表轮询 + 无人值班兜底接警。
- **AI 降级**：未配置 `DEEPSEEK_API_KEY`、超时、限流、熔断或返回非法 JSON 时，自动回落规则打分并标注 `model_version=rule-fallback`，不阻塞入库；LLM 判定「非负面」时强制压至观察级（≤20 分，低于预警线），从机制上保证非负面不预警；接口同时返回 `isNegative=false`，列表/详情以「非负面」标签展示，不再复用 0–49 档的「轻微抱怨」。
- **真实采集适配器**：B站 / 贴吧 / 百度资讯 / 微博 / 微信公众号按「公开搜索结果」低频抓取（可翻页、可配频率与 Cookie），抓取失败优雅降级不阻塞主链路；微博使用登录态 Cookie 抓取登录后公开可见的搜索结果，**Cookie 失效时任务标记 `failed` 并告警**（不会伪装成「成功但 0 条」）。未实现真实采集的平台不登记占位适配器；小红书/抖音网页数据依赖签名机制，属于反爬突破，不在本期范围。**微信（v1.18）**：通道（Provider）与内容类型（Extractor）两级可插拔，当前 `public_page` 通道抓取公众号文章（标题/公众号名/发布时间/摘要），命中验证码即熔断并标记 `failed`，**不识别验证码、不轮换 Cookie、不用代理**；公众号账号搜索入口实测恒为空，账号解析能力保留给后续 `official` / `thirdparty` 通道，落 `wechat_account` 信源表而非 `yuqing_post`；视频号无公开 Web 检索入口，不做。定时自动采集可启停，调度器每 5 分钟巡检到期适配器。**v1.23 多入口**：同一平台的不同入口共用 `platform_code`（B站评论区仍记 `bilibili`、贴吧吧内列表仍记 `tieba`、微博话题仍记 `weibo`），采集管理里仍是一条适配器，靠 `lastMetrics.comments` 等指标区分入口产出——既避免同一批列表被重复抓取两次，也避免「B站评论区」把平台维度拆碎。新增知乎适配器（`zhihu`，**默认停用**）：站内搜索需 `x-zse-96` 签名、未登录问答页返回 403，故只做「搜索引擎 `site:zhihu.com` 发现 + 摘要降级」。**黑猫投诉未接入**：列表页为纯 JS 渲染、数据接口需私有参数（实测返回 `10005 操作失败`），继续尝试属逆向私有接口，与「不做反爬突破」直接冲突。
- **异步任务**：导入、造数、聚类、向量化、报表均落任务表并支持进度查询与失败重跑；进程重启后的滞留任务可用 `python scripts/fix_stuck_tasks.py` 清理。

---

## 5. 验证与测试

```bash
# 一键门禁（= ruff + pytest + npm ci + lint + type-check + test + build）
bash scripts/ci.sh

cd backend
python -m pytest -q                     # 单元 + 端到端，全量约 290 个用例
python -m ruff check .                  # 静态检查（配置见 backend/ruff.toml）
python scripts/smoke_test.py            # 真实启动服务并依次调用关键接口
python scripts/fix_stuck_tasks.py       # 运维：清理进程重启后滞留的 queued/running 任务
python scripts/reset_alert_rules.py     # 运维：把分级预警规则恢复为默认口径（50/70/90）

cd ../frontend
npm run lint                            # ESLint（eslint.config.mjs）
npm run type-check                      # vue-tsc --noEmit
npm run test                            # Vitest（src/**/*.spec.ts）
```

> **测试库隔离（v1.33）**：`pytest` 不再写业务库。`conftest.py` 会把 `settings.DB_NAME`
> 切到 `<DB_NAME>_test`（可用环境变量 `TEST_DB_NAME` 覆盖），启动时 drop/create 该库并写入与
> 生产同源的种子数据；库名不含 `test` 或与业务库相同会**直接中止**。
> 因此跑完测试**不需要**再清理演示库；`scripts/clear_demo_data.py` 仅用于清理手工造数/示例导入。

- 单元测试：
  - `tests/test_matcher.py`（9 例）——按词匹配、否定抑制、白名单、灵敏度阈值、窗口限制。
  - `tests/test_scoring.py`（14 例）——等级映射、阈值开闭区间、传播趋势、确定性。
  - `tests/test_model_config.py`（8 例）——模型配置管理、密钥掩码与「当前使用」唯一性。
  - `tests/test_config_guards.py`（11 例）——弱口令 / 占位密钥的启动期 fail-fast 守卫。
  - `tests/test_task_polling.py`（3 例）——异步任务轮询的截止时间语义（不依赖数据库）。
  - `tests/test_ingest_terms.py`（3 例）——倒排表构造的过滤规则与 `pos` 定位（不依赖数据库）。
- 端到端测试：`tests/test_api_flow.py`（32 例），覆盖 AC-001 ~ AC-015 抽样，含导入过滤与错误明细、误报与软删除、派单闭环与时间线、看板、检索、聚类、报表（含 PDF 中文字体）、配置密钥掩码、乐观锁冲突、批量逐条结果、操作日志。
- 前端校验：`npm run lint`（ESLint）、`npm run type-check`（`vue-tsc --noEmit`）、
  `npm run test`（Vitest，覆盖 composables/utils 等纯逻辑）、`npm run build`（构建已内置类型检查）。
- 静态检查：`python -m ruff check app tests scripts`（`backend/ruff.toml`，启用 E4/E7/E9 + F + I + B 规则）。

> **用例与演示数据已解耦**：`test_import_negative_only` 会自建主体词与「主体词 + 负面词」规则、结束后清理，
> 因此不再依赖 `init_db.py` 的「深大」种子词，`seed_baiyun_keywords.py` 切换主题后依然能跑。当前实测：
> **80 用例 → 79 通过 / 1 跳过**（跳过项为 `test_cursor_pagination`：库中数据量不足以触发游标分页）。

手工验收建议：登录 `admin` → 「监控列表 → 模拟造数」生成 300 条 → 观察只有负面命中入库、预警中心产生分级预警、看板图表更新 → 派单后以 `operator` 登录在「我的待办」流转并归档 → 在「报表中心」导出 PDF/Excel。

### 5.1 运维与造数脚本（`backend/scripts/`）

| 脚本 | 用途 |
| --- | --- |
| `init_db.py` | 建库 + 建表 + 种子（角色/权限/用户/字典/关键词/预警规则/值班表），幂等；`--with-demo N` 附带造数 |
| `fix_stuck_tasks.py` | 清理进程重启后滞留的 `queued`/`running` 任务 |
| `smoke_test.py` | 冒烟测试：启动服务后依次调用关键接口（脚本自启的临时服务关闭验证码以便自动登录；若连到已在运行且开启验证码的服务，会提示先临时设 `CAPTCHA_ENABLED=false`） |
| `reset_alert_rules.py` | 恢复分级预警规则为默认口径（50/70/90） |
| `seed_baiyun_keywords.py` | 幂等写入「广东白云学院」主题词、来源字典与适配器登记 |
| `clear_demo_data.py` | 清除 `source_type='generate'` 模拟舆情及衍生数据；`--include-sample-import` 连带 `example.com` 示例导入、`--include-test-artifacts` 连带 pytest 残留（测试主体/测试负面词/规则/临时导入任务/自动化工单）；支持 `--dry-run` |
| `make_sample_history.py` | 生成 44 行真实感历史样本 CSV |
| `import_history.py` | 导入历史样本并输出打分/预警验证摘要 |
| `normalize_platform_codes.py` | 归一存量 `platform_code`（中文名转编码）并同步重算指纹与预聚合，支持 `--dry-run` |
| `seed_social_adapters.py` | 幂等登记微博 / 微信 / 知乎适配器行（微信、知乎默认停用）、补齐新入口的平台字典、软删历史占位行，支持 `--dry-run` |
| `probe_weibo_cookie.py` | 探测 `WEIBO_COOKIE` 是否有效（只打印卡片数/登录墙，不输出凭据），适配器落地或排障前先跑 |
| `probe_wechat_cookie.py` | 探测微信公开页通道是否可用（只发 1 次请求，打印结果条数/首条标题与时间，命中验证码直接提示不要重试） |
| `migrate_wechat_fields.py` | 微信适配器增量 DDL（`yuqing_post.content_type` 列 + `wechat_account` 表），幂等可重跑，支持 `--dry-run` |

---

## 6. 配置说明（backend/.env）

配置分六组，完整键名与默认值见 `backend/.env.example`。

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `APP_ENV` / `DEBUG` / `API_PREFIX` / `CORS_ORIGINS` / `TIMEZONE` | dev / true / `/api/v1` / 本地来源 / `Asia/Shanghai` | 应用基础配置 |
| `DB_*` | 127.0.0.1 / 3306 / root / 123456 / yuqingfenxi | 数据库连接与连接池（`DB_POOL_SIZE` 等） |
| `SECRET_KEY` | 空（占位） | **生产必须修改**：用于 JWT 签名与模型密钥加密存储；非 dev 环境留空/占位则拒绝启动 |
| `ACCESS_TOKEN_EXPIRE_MINUTES` / `REFRESH_TOKEN_EXPIRE_MINUTES` | 120 / 10080 | 令牌有效期 |
| `LOGIN_MAX_FAIL` / `LOGIN_LOCK_MINUTES` / `LOGIN_RATE_LIMIT_PER_MINUTE` | 5 / 15 / 10 | 登录失败锁定与限流 |
| `CAPTCHA_ENABLED` / `CAPTCHA_LENGTH` / `CAPTCHA_TTL_SECONDS` / `CAPTCHA_MAX_VERIFY_ATTEMPTS` | true / 4 / 120 / 5 | 登录图形验证码开关、字符数、有效期与单张错误次数上限（**默认开启**；置 false 时接口返回 `enabled=false` 且登录不校验，仅用于测试与应急停用） |
| `CAPTCHA_IP_LIMIT_PER_MINUTE` / `CAPTCHA_ACCOUNT_LIMIT_PER_MINUTE` | 10 / 6 | 验证码获取频率限制（同 IP / 同账号每分钟次数），存储为进程内滑动窗口 |
| `CAPTCHA_IMAGE_WIDTH` / `CAPTCHA_IMAGE_HEIGHT` | 140 / 48 | 验证码图片尺寸（像素） |
| `DEMO_SEED_PASSWORD` | `admin123` | 演示账号播种口令（**生产必须修改**） |
| `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL` | 空 / api.deepseek.com / deepseek-chat | 留空即进入纯规则模式，界面显示「AI 增强未启用」 |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRY` / `LLM_CIRCUIT_FAIL_THRESHOLD` / `LLM_CIRCUIT_OPEN_SECONDS` | 10 / 2 / 5 / 60 | LLM 超时、重试与熔断 |
| `IMPORT_MAX_FILE_MB` / `IMPORT_MAX_ROWS` / `IMPORT_ASYNC_THRESHOLD_ROWS` / `EXPORT_MAX_ROWS` / `BATCH_MAX_IDS` | 20 / 100000 / 2000 / 200000 / 500 | 导入导出上限与异步阈值 |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` / `SEMANTIC_TOPK_MAX` | bge-small-zh-v1.5 / 512 / 50 | 语义检索向量配置 |
| `EMBEDDING_PROBE_BGE` / `EMBEDDING_PROBE_TIMEOUT_SECONDS` | false / 30 | 是否在启动时探测本地语义模型（需已安装 `sentence-transformers` 且模型已缓存）。false 时使用零依赖哈希向量，**请求路径零阻塞** |
| `DEFAULT_SILENCE_MINUTES` / `DASHBOARD_REFRESH_SECONDS` / `STAT_MATERIALIZE_MINUTES` | 30 / 30 / 5 | 预警静默期、看板轮询、统计预聚合物化周期 |
| `TASK_WORKERS` | 4 | 后台线程池工作线程数 |
| `INGEST_LLM_MAX_PER_TASK` | 5 | 单次导入/造数/采集任务最多调用 LLM 复核的条数，其余走规则打分；调大提升 AI 覆盖率但任务耗时按约 3s/条线性增长 |
| `COLLECT_KEYWORD` / `COLLECT_PROBE_WORDS` / `COLLECT_MAX_PAGES` / `COLLECT_MAX_QUERIES` | 广东白云学院 / 12 个负面词 / 2 / 4 | 采集主体词、负面探测词、翻页上限、单轮查询组合上限（组合数 × 页数 = 请求数，风控站点建议 3~4） |
| `COLLECT_REQUEST_JITTER_SECONDS` / `COLLECT_MAX_REQUESTS_PER_RUN` / `COLLECT_BLOCK_COOLDOWN_MINUTES` | 1.5 / 30 / 30 | 请求间隔随机抖动、单轮请求硬上限、命中风控后的冷却分钟数（冷却期内该适配器直接跳过，不再撞墙） |
| `COLLECT_MAX_CONCURRENCY` / `COLLECT_STARTUP_JITTER_SECONDS` | 1 / 60 | 采集并发度（1 = 全平台串行，避免同一出口 IP 的 QPS 叠加）与到期后随机错峰上限 |
| `COLLECT_QUERY_PLANNER_ENABLED` / `COLLECT_QUERY_PLANNER_TTL_SECONDS` | true / 300 | 是否用「主体词（含别名）× 启用中的负面词」库驱动生成搜索词（关闭则回落 `COLLECT_PROBE_WORDS`），以及计划的缓存 TTL |
| `COLLECT_PREFILTER_STRICT` | false | 采集侧粗筛严格模式：true 时丢弃「标题与正文都不含任何主体词/别名」的条目；默认只统计 `skippedIrrelevant`，不丢弃 |
| `COLLECT_DETAIL_ENABLED` / `COLLECT_DETAIL_MAX_PER_RUN` / `COLLECT_DETAIL_TIMEOUT_SECONDS` / `COLLECT_DETAIL_MIN_CHARS` | false / 5 / 10 / 60 | 按需进详情页补全正文（默认关闭）：单轮最多补几篇、请求超时、正文短于多少字才补。B站走官方 view 接口（av/BV 均支持），百度抓结果链接正文，贴吧抓首楼；受配额与风控熔断约束，失败不影响入库 |
| `COLLECT_BILIBILI_COMMENTS_ENABLED` / `COLLECT_BILIBILI_COMMENT_VIDEOS` / `COLLECT_BILIBILI_COMMENT_CHARS` | true / 3 / 1200 | B站评论区入口：把高赞评论并入正文（负面密度远高于视频简介），单轮最多几个视频、拼接多少字符；走官方 wbi 评论接口 |
| `COLLECT_TIEBA_BAR_ENABLED` / `COLLECT_TIEBA_BAR_ITEMS` | true / 8 | 贴吧吧内列表入口：直接打开「主体词同名吧」的主题列表，补搜索入口漏掉的吧内讨论；列表无发帖时间，用最后回复时间近似（解析不到则不入库） |
| `COLLECT_WEIBO_TOPIC_ENABLED` | true | 微博话题入口：把 `#主体词#` 话题搜索排在最前（与搜索同源，仍用 `WEIBO_COOKIE`，`platform_code` 仍是 `weibo`） |
| `COLLECT_ZHIHU_ENABLED` / `COLLECT_ZHIHU_QUERIES` | false / 2 | 知乎入口：只能用搜索引擎 `site:zhihu.com` 发现 + 摘要降级（站内搜索需 `x-zse-96` 签名、未登录问答页 403）；默认停用，开启后产出以「问题标题 + 摘要」为主 |
| `COLLECT_MAX_AGE_DAYS` | 0 | 只收录最近 N 天的采集结果，**0 = 不限制（本项目演示环境取 0，旧帖也入库）**。注意旧帖会进入趋势图与预警，需靠列表的「发布时间 / 入库时间」两列区分；仅作用于采集适配器，导入数据不受影响。**采集结果缺发布时间时一律不入库**（避免兜底成入库时间），该约束不可关闭 |
| `BILIBILI_COOKIE` / `BAIDU_COOKIE` / `WEIBO_COOKIE` | 空 | 各平台浏览器登录后的完整 Cookie，只写 `backend/.env`；微博为必需项，未配置则只告警返回空 |
| `WEIBO_REQUEST_INTERVAL_SECONDS` / `WEIBO_MAX_AGE_DAYS` | 5 / 180 | 微博请求间隔与只收录最近 N 天内容（0 = 不限制；综合排序会返回十几年前旧帖） |
| `WECHAT_PROVIDER` / `WECHAT_COOKIE` | public_page / 空 | 微信采集通道与可选 Cookie（单凭证）；通道未实现时只告警返回空 |
| `WECHAT_REQUEST_INTERVAL_SECONDS` / `WECHAT_REQUEST_JITTER_SECONDS` | 6 / 1.5 | 微信请求间隔与随机抖动，入口对频率极敏感 |
| `WECHAT_MAX_PAGES` / `WECHAT_MAX_REQUESTS_PER_RUN` / `WECHAT_DETAIL_MAX_PER_RUN` | 2 / 40 / 8 | 翻页上限、单轮请求硬上限、单轮最多抓正文篇数 |
| `WECHAT_FETCH_DETAIL` | false | 是否进详情页取正文。**默认关闭**：搜狗跳转链会跳反爬验证页，且需复现前端 JS 生成的 `k`/`h` 参数（属绕过反爬，不做），正文用搜索摘要 |

---

## 7. 已知边界（本期范围外）

- 不实现真实全网爬虫与反爬突破，采集适配器仅覆盖「公开搜索结果」的低频抓取；小红书/抖音为占位登记（网页端数据依赖 `x-s` / `__ac_signature` 签名，属反爬突破）。B站未登录时受风控、贴吧当前网络不可达、百度高频请求间歇性触发安全验证、微博登录态高频搜索会限流，均为优雅降级（告警 + 返回空结果）。
- 微博登录态 Cookie 有有效期（当前约 2026-11 中旬到期），过期后适配器 `last_status` 转 `failed` 并在日志/前端提示更新 `WEIBO_COOKIE`；建议使用独立的采集小号，低频（单轮 ≤ 4 个查询、间隔 5s）运行。
- 登录验证码与登录限流均使用进程内存储（未接 Redis）：服务重启后已发放的验证码立即失效（用户重新获取即可）；多实例/水平扩容部署必须把两者迁移到 Redis，否则 A 实例发放的验证码在 B 实例校验必然失败。
- 搜索入口普遍会混入旧帖：百度能搜出 2022 年的微博、微博综合排序能返回 2013 年内容。本项目把 `COLLECT_MAX_AGE_DAYS` / `WEIBO_MAX_AGE_DAYS` 设为 0（不限制），旧帖也会入库，靠列表与详情页的「发布时间 / 入库时间」两列区分；同时**采集结果必须带发布时间**（缺时间直接丢弃，绝不用入库时间兜底），因此「抓取数」通常远大于「入库数」，`skippedNoTime` / `skippedStale` 会在日志与采集返回体中给出明细。
- 全系统时间口径统一为 `Asia/Shanghai`（`settings.TIMEZONE`，`timeutil.now()` 返回 naive 北京时间，MySQL 列为 `DATETIME` 不做时区转换）：**发布时间**指原文链接中文章的发布时间，**入库时间**指该条舆情进入本系统的时间，两者都是北京时间但语义不同，旧帖会出现明显差异。
- 不接入真实短信与电话外呼网关：模拟发送同样落库并标记 `isSimulated`，SMTP 配置后邮件可真实发送。
- 不做多租户与组织隔离，不做移动原生 App（仅响应式 Web，断点 1440/1024/768/375）。
- 语义检索默认使用零依赖哈希向量兜底；安装 `sentence-transformers` 并置 `EMBEDDING_PROBE_BGE=true` 后切换为 `bge-small-zh` 真语义模型。
- `sys_model` 模型配置管理已交付（v1.5），但 LLM 调用链路仍按环境变量 `DEEPSEEK_*` 解析，尚未接入 `sys_model` 表（列为后续项）。
- LLM 复核在边界样本上判定存在波动（`temperature=0.2`），可经误报标记人工修正并进入误报池调优。
