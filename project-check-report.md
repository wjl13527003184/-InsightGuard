# 项目检查与优化报告：yuqingfenxi-demo

> 检查时间：2026-10-28 ｜ 检查范围：`d:\作业\wordspace\langgraph-demo\yuqingfenxi-demo` ｜ 扫描模式：`deep`
> 动态验证：**已执行**（后端 `ruff` / `pip check`，前端 `vue-tsc --noEmit` / `npm audit`；`pytest` 主动跳过，原因见 §2.3）
> 规约基线：`specs/yuqing-analysis-platform.specs.md` v1.32

## 一、总览

| 指标 | 值 | 指标 | 值 |
|---|---|---|---|
| 健康度指数 | **68 / 100**（人工复核后修正，见附录 A） | 扫描文件数 | 225 |
| 代码总行数 | 46,548 | 受控文件数（git） | 228 |
| 后端规模 | 34 个服务 + 20 个适配器文件 + 38 张表 + 24 个运维脚本 | 前端规模 | 22 个页面 + 10 个组件 + 5 个 composable |
| 测试规模 | 23 个测试模块（约 300 用例） | 问题总数 | 26（去噪后，原始机械扫描 52 条） |

| 优先级 | 数量 | 含义 |
|---|---|---|
| 🔴 P0 | 2 | 阻断/数据安全，立即处理 |
| 🟠 P1 | 8 | 高收益，本迭代处理 |
| 🟡 P2 | 13 | 改进项，计划处理 |
| 🟢 P3 | 3 | 锦上添花 |

**总体判断**：这是一个**业务实现完成度很高、工程化程度中等偏上**的项目。值得肯定的地方不是"能跑"，而是几处关键设计已经做过收敛：统计口径单点收敛在 `services/stats.py`、LLM 熔断降级不阻塞链路、采集侧有令牌桶/配额/冷却/串行门、前端令牌续期做了单飞与冷却、ECharts 按需引入与路由懒加载都已落地。**主要债务集中在四类**：测试与数据库的隔离缺失、采集链路同步阻塞、数据库变更无版本化迁移、前端巨型组件与类型契约缺失。

---

## 二、实测验证结果

### 2.1 通过项

| 检查 | 命令 | 结果 |
|---|---|---|
| 后端静态检查 | `python -m ruff check .` | ❌ 4 项（3×I001 导入排序，1×F401 未使用导入），均可 `--fix` |
| 后端依赖一致性 | `python -m pip check` | ⚠️ 环境冲突：`optimum-onnx` 要求 `transformers<4.58`，实际 5.17.0 |
| 前端类型检查 | `npm run type-check`（vue-tsc --noEmit） | ✅ 通过，0 错误 |
| 前端依赖审计 | `npm audit --audit-level=high` | ✅ 无 high/critical；存在 1 条 moderate（见 PERF-010） |

### 2.2 未执行项

| 检查 | 命令 | 未执行原因 |
|---|---|---|
| 后端单元/接口测试 | `python -m pytest -q` | **主动跳过**：`tests/conftest.py:29-35` 明确说明用例直连业务库并写入真实数据（报表任务、报表文件、舆情记录）。执行会污染演示库，与"测试数据必须清理"的既有约束冲突。见 ERR-001 |
| 前端构建 | `npm run build` | 会写 `frontend/dist/`，属可重新生成的产物，本轮未做（`type-check` 已覆盖类型层面） |

### 2.3 环境类问题（不计为项目缺陷）

- `pip check` 的 `optimum-onnx` / `transformers` 冲突来自**全局 Python 环境**，本项目 `requirements.txt` 未声明二者，不影响项目运行；建议改用项目级 venv 隔离。

---

## 三、错误（Error）—— 有实测或确定性证据

### ERR-001 测试套件直连业务库，用例具有真实副作用

- **类别**：DEP ｜ **性质**：错误 ｜ **优先级**：🔴 P0
- **证据**：`backend/tests/conftest.py:29-35`（注释自认"用例会写入真实数据"，标注 `TEST-001`）；`tests/conftest.py:51-53` 直接 `TestClient(app)` 复用 `settings` 指向的业务库
- **影响**：① 跑一次测试就在演示库生成报表任务/文件/舆情，与项目"清理测试数据"的硬约束正面对撞；② 测试之间互相污染，历史遗留数据让断言变成"碰巧通过"；③ 无法在 CI 上安全运行，直接导致 ERR-004；④ 反复清理成本远高于一次性建隔离库
- **修复动作**：
  1. 建立独立测试数据库（`DB_NAME` 前缀含 `test`），`conftest` 启动时用 `init_db` 建表、结束时 drop
  2. 每个用例包裹事务并在 teardown 回滚，禁止用例内自行 commit
  3. 报表文件、`backend/storage/` 输出目录在测试期重定向到 `tmp_path`
  4. 加一条防护：若连接库名不含 `test`，直接 `pytest.exit()` 拒绝运行
- **预估工作量**：4h ｜ **可自动修复**：否 ｜ **来源**：实测（跳过原因）+ 静态 ｜ **置信度**：high

### ERR-002 手动采集接口在请求链路内同步完成抓取 + LLM + 入库

- **类别**：PERF ｜ **性质**：错误 ｜ **优先级**：🔴 P0
- **证据**：`backend/app/api/v1/collect.py:311` 直接调用 `collect_service.run_adapter_task(code)`；该函数体位于 `collect_service.py:511-630`，内含外网抓取、详情补全（`base.py:317-336`）、LLM 复核、`ingest_batch` 入库。前端为此把 axios 超时单独放到 120s（`frontend/src/api/request.ts:159`），是"这条接口确实很慢"的旁证
- **影响**：单次请求占用一个 uvicorn worker 数十秒；多平台连点时后续请求全部排队（另有 `GlobalGate` 串行门 `adapters/rate_limit.py:196-224` 会抛 `GateBusy`）；网关/反代默认超时（多为 30–60s）会先断开，前端拿到 504 但后台仍在写库，形成"假失败真入库"；违反 NFR-004「任务不阻塞服务」的同类要求
- **修复动作**：
  1. 该接口改为**立即返回任务标识**（复用既有 `collect_task` / `task_id` 机制），不再在请求内跑抓取
  2. 实际抓取交给采集专用线程池（`tasks/executor.py` 已有 `COLLECT_MAX_CONCURRENCY`）
  3. 前端改为提交后轮询任务状态（`usePagedList` 之外的既有任务轮询模式可直接复用）
  4. 保留一个仅管理员可用的"同步调试"开关，默认关闭
- **预估工作量**：6h ｜ **可自动修复**：否 ｜ **来源**：静态（确定调用链）｜ **置信度**：high

### ERR-003 静态检查未通过（4 项，可自动修复）

- **类别**：QUA ｜ **性质**：错误 ｜ **优先级**：🟠 P1
- **证据**：`python -m ruff check .` → `3× I001 unsorted-imports`、`1× F401 unused-import`，退出非 0
- **影响**：既有质量门禁处于"能过但不绿"的状态，久而久之没人再看，等于门禁失效
- **修复动作**：
  1. 执行 `python -m ruff check . --fix` 并复核 diff
  2. 把 `ruff check` 与 `npm run type-check` 固化为提交前钩子与 CI 步骤
- **预估工作量**：0.3h ｜ **可自动修复**：是 ｜ **来源**：实测 ｜ **置信度**：high

### ERR-004 数据库变更无版本化迁移，规约要求的 Alembic 未落地

- **类别**：DEP ｜ **性质**：错误 ｜ **优先级**：🟠 P1
- **证据**：`backend/requirements.txt:17` 声明 `alembic==1.14.0`，但仓库内无 `alembic.ini`、无 `versions/` 目录；实际变更方式为 `scripts/init_db.py` + 17 个手写 `migrate_*` / `normalize_*` 脚本（`backend/scripts/` 共 24 个脚本）；`main.py:29-43` 的 `_verify_schema` 只做"缺表报错"，不校验列/索引差异
- **影响**：违反 NFR-018；现网与代码的 schema 漂移（缺列、缺索引、`ngram` 索引未建）无法自动发现，只会在运行期以 500 或慢查询形式暴露；新环境部署只能"猜该跑哪几个脚本、按什么顺序"
- **修复动作**：
  1. 引入 Alembic，以当前库为基线生成初始 revision
  2. 把 17 个 `migrate_*` 脚本按时间顺序改写为 revision，数据修复部分保留为可重跑的 data migration
  3. 启动期改为执行 `alembic upgrade head`（或独立的 `scripts/migrate.py` 前置步骤），移除 `_verify_schema` 的"只报错"逻辑
  4. 在 README/`启动.txt` 固化"部署 = 装依赖 + upgrade head + 起服务"三步
- **预估工作量**：8h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### ERR-005 前端缺 lint / 单测 / CI，质量门禁只有类型检查一条腿

- **类别**：DEP ｜ **性质**：错误 ｜ **优先级**：🟠 P1
- **证据**：`frontend/package.json:7-12` 仅 `dev/build/type-check/preview`，无 `lint`、无 `test`；工具链探测 `npm test` → `blocked`（"package.json 未声明 test 脚本"）；仓库无 `.github/workflows`、无 `.gitlab-ci.yml`（扫描 `DEP-002`）
- **影响**：22 个页面、近 1.4 万行前端代码处于"只有编译期类型"的保护下；`Record<string, any>` 一旦铺开，类型检查的保护力也会被绕过；后端 23 个测试模块无法在合并前自动跑（受 ERR-001 阻塞）
- **修复动作**：
  1. 引入 ESLint（`eslint-plugin-vue` + `@typescript-eslint`）与 Prettier，先以 `warn` 上线再逐步收紧
  2. 引入 Vitest：优先覆盖 `composables/`（`usePagedList`/`useEcharts`）、`utils/format.ts`、`api/request.ts` 的错误分支
  3. 建立 CI 三件套：`ruff + pytest`（依赖 ERR-001）与 `eslint + vue-tsc + vitest`
  4. 覆盖率只对核心纯函数设门槛（NFR-017 的口径），不对页面设门槛，避免形式主义
- **预估工作量**：10h ｜ **可自动修复**：否 ｜ **来源**：实测（`npm test` blocked）+ 静态 ｜ **置信度**：high

---

## 四、风险（Risk）—— 条件触发即出问题

### RISK-001 限流 / 熔断 / 验证码 / 缓存全部是单进程内存态，多 worker 即失效

- **类别**：PERF ｜ **性质**：风险 ｜ **优先级**：🟠 P1
- **证据**：`adapters/rate_limit.py:114-224`（`TokenBucket`/`Quota`/`Cooldown`/`GlobalGate` 均为进程内对象）；验证码答案存内存（`services/captcha_service.py`）；看板缓存 `dashboard_service.py:30` 的 `TTLCache`；关键词缓存 `matcher.py:556-580`；启动方式 `start-backend.cmd:15` 目前是单进程 `uvicorn`
- **影响**：当前单进程部署下行为正确，但这四个机制**是横向扩展的硬阻塞点**：一旦 `--workers 4` 或多副本，配额与频控按进程各算一份（等于放开 4 倍），验证码在另一进程校验必然失败，看板缓存各算各的导致数字不一致。项目已有 200 并发（NFR-020）的目标，这条会先撞上
- **修复动作**：
  1. 明确写死"当前架构单进程"的部署约束，在 README 与 `main.py` 启动日志里显式声明
  2. 需要扩容时，把跨进程共享状态抽成统一接口（计数器/集合），优先用 Redis 实现，业务侧只依赖接口
  3. 缓存类（看板/关键词/配置）可先做"版本号 + 失效广播"，比全量上 Redis 成本低
  4. 验证码是最必须外置的一类（一次性语义不能分片）
- **预估工作量**：12h（含 Redis 接入与降级） ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-002 路由靠 importlib 动态挂载，漏挂与异常被静默吞掉

- **类别**：STR ｜ **性质**：风险 ｜ **优先级**：🟠 P1
- **证据**：`backend/app/api/v1/router.py:36-47`，按 `MODULES` 列表 `importlib.import_module`，`ModuleNotFoundError` 只记 warning 后 `continue`
- **影响**：改名/拼写错误/循环导入导致的挂载失败，在编译期、类型检查、单测里**都不会报错**，表现为"接口 404"；也会让"131 个孤立文件"这类静态判断失真（机械扫描正是因此把 13 个 `api/v1/*.py` 全判成孤立文件）
- **修复动作**：
  1. 改为显式 `include_router(auth.router)` 的静态写法，让 IDE 与类型检查能发现漏项
  2. 若必须保留动态注册，启动期加断言：`MODULES` 里的每个模块都必须成功挂载，否则启动失败
  3. 加一条测试：遍历 `app.routes` 断言 13 个前缀齐全
- **预估工作量**：1.5h ｜ **可自动修复**：是 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-003 每个请求都查库加载权限码，没有缓存

- **类别**：PERF ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：`backend/app/core/deps.py:86-94` → `resolve_user_by_token`（`:58-83`）→ `_load_permission_codes`（`:45-55`），每次请求固定产生「查用户 + 查角色（懒加载）+ 查权限（三表 join）」；超级管理员走 `select` 全表权限
- **影响**：所有接口在业务逻辑之前先付 2–3 次查询的固定成本；`200 并发`目标下这部分是纯损耗，且与业务数据量无关、收益明确
- **修复动作**：
  1. 权限码集合按 `user_id` 做进程内 TTL 缓存（可复用 `matcher.py:556-580` 的既有模式）
  2. 角色/权限变更时调用统一的 `invalidate_permission_cache(user_id)`，与 `invalidate_matcher()` 同级
  3. 超级管理员的"全表权限"改为常量通配（`*`），不要每次查表
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-004 服务层直接持有 Session，规约要求的分层（repositories）未落地

- **类别**：STR ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：NFR-015 要求 `api → services → repositories → models`；实际 `app/` 下无 `repositories/` 目录，34 个 service 直接 `db.execute(select(...))`；`api/v1` 层也直接持有 Session（如 `collect.py:311` 一带）
- **影响**：查询逻辑与业务规则混在一起，导致两个后果：① 单测一个打分/预警规则也要构造 DB；② 同一实体在不同 service 里出现多份近似查询（机械扫描识别出 5 组近似重复代码，`ArchiveView`/`RecycleView`、两个 `migrate_*`、两个 `seed_*` 是其中代表）
- **修复动作**：
  1. 不为架构而架构：只对"被 2 个以上 service 复用的查询"抽 repository（舆情列表/统计/权限/关键词），其余保持现状
  2. 优先把"跨 service 重复的过滤条件"收进现有的 `stats.py` 式单点，而不是新建一层转发
  3. 纯算法模块（`scoring.py`/`matcher.py`/`text_norm.py`）保持无 Session 依赖——这已经做对了，应作为其它模块的样板
- **预估工作量**：16h（分批） ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### RISK-005 分页与参数契约不统一，`PageParams` 是死代码

- **类别**：QUA ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：`backend/app/core/response.py:76-84` 定义 `PageParams`，全仓**零引用**；各接口手写 `Query(1, ge=1)` / `Query(20, ge=1, le=200)`（如 `api/v1/posts.py:81-84`、`posts.py:106-107`）
- **影响**：上限值在不同接口间漂移（200 / 100 / 无上限），大 `pageSize` 可被用来放大查询压力；前端 `usePagedList` 只能按最宽松假设实现，无法做统一校验
- **修复动作**：
  1. 统一走 `PageParams` 依赖，把所有列表接口的 `page/pageSize` 收敛为一处默认值
  2. 统一上限并写入规约第 6 章
  3. 删除或启用 `PageParams`，不留"看起来是规范其实没人用"的代码
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-006 接口无 `response_model`，前端类型契约靠手抄

- **类别**：DEP ｜ **性质**：风险 ｜ **优先级**：🟠 P1
- **证据**：`core/response.py:39-68` 的 `ok/fail/page/cursor_page` 返回 `dict`；路由函数签名统一 `-> dict`（如 `collect.py:295-316`）；前端对应位置大量 `Record<string, any>`（`MonitorListView.vue:444,448,459,477,479,486,489`）
- **影响**：OpenAPI 文档与实际响应不一致，`/docs` 的可信度下降；前端类型全靠人工维护，字段改名不会报错，只在运行期变成 `undefined` 渲染；这正是 `npm run type-check` 全部通过却依然可能线上错字段的原因
- **修复动作**：
  1. 为高频接口补 Pydantic 响应模型（列表、详情、看板、任务状态），先做 20% 覆盖 80% 流量的那部分
  2. 前端用 OpenAPI 生成 TS 类型（`openapi-typescript`），淘汰手写 `Record<string, any>`
  3. 生成物入库并在 CI 校验"未漂移"
- **预估工作量**：20h（分批） ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-007 前端三个巨型组件，职责边界已消失

- **类别**：QUA ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：`MonitorListView.vue` 889 行（template 1–409，script 411–795 内含约 26 个响应式状态、24 个函数、4 个 dialog + 1 个抽屉 + 1 个独立弹窗），同时承担"列表查询 / 批量处置 / 导出 / Excel 导入 / 造数 / 采集管理"6 个职责域；`LoginView.vue` 942 行中 `308–942` 是 CSS（约 67%）；`system/KeywordView.vue:333-334/413-414/488-489` 三套 `page/pageSize/total` 逐字重复且未用 `usePagedList`
- **影响**：任何一处改动都要在 900 行里定位；组件无法被复用也无法被单测；样式改动风险高于逻辑改动
- **修复动作**：
  1. `MonitorListView` 按职责域拆为「列表主体 + 采集管理抽屉 + 导入/造数弹窗」，采集管理整块独立成路由或抽屉组件
  2. `LoginView` 的 634 行 CSS 抽到独立样式文件/设计令牌，组件只留结构
  3. `KeywordView` 三套分页收敛为三个 `usePagedList` 实例
  4. 建立"单文件 400 行"软上限，超限即拆
- **预估工作量**：12h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-008 列表请求无取消/去重，存在旧响应覆盖新数据的竞态

- **类别**：PERF ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：全仓检索 `AbortController | CancelToken | signal` **0 命中**；`composables/usePagedList.ts:31-63` 的 `load()` 无请求序号校验；`DefaultLayout.vue:100-101` 用 `route.fullPath` 做 keep-alive key，带 query 变化会生成多份页面实例
- **影响**：快速切页/连续改筛选时，先发后到的响应会覆盖后发的正确结果（用户看到"筛选没生效"）；多实例缓存也放大了这种概率
- **修复动作**：
  1. 在 `usePagedList` 内加请求序号（后发为准）与 `AbortController` 取消
  2. 全局请求层提供 `dedupe: true` 选项，对 GET 做同参合并
  3. keep-alive 的 key 改为 `route.name`，query 变化不新建实例
- **预估工作量**：4h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### RISK-009 Element Plus 与图标全量注册，无法 tree-shake

- **类别**：PERF ｜ **性质**：风险 ｜ **优先级**：🟠 P1
- **证据**：`frontend/src/main.ts:3,21` 全量 `app.use(ElementPlus)` + `element-plus/dist/index.css`；`:5,23-25` `import * as ElementPlusIcons` 后循环注册**全部图标**
- **影响**：图标库与组件库整体进入 bundle，首屏 JS/CSS 体积与解析时间被无谓放大；对 375px 移动端（NFR-010/011）不友好。项目已经把 ECharts 按需化（`useEcharts.ts:1-29`）与路由分包做好，唯独这里退化，属于"一半按需一半全量"
- **修复动作**：
  1. 接 `unplugin-vue-components` + `unplugin-auto-import` 做 ElPlus 按需引入
  2. 图标改为显式按需 import（页面里用到的 icon 才引入）
  3. 改完对比 `build` 产物的 chunk 体积，把数字写进验收
- **预估工作量**：4h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-010 ECharts 版本存在 XSS 公告，当前锁定在受影响范围

- **类别**：DEP ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：`npm audit` → `echarts <6.1.0` moderate，`GHSA-fgmj-fm8m-jvvx`（XSS）；`frontend/package.json:17` 为 `^5.5.1`
- **影响**：图表 tooltip/label 会渲染来自舆情数据的文本，若含构造内容存在注入面；虽为 moderate，但本项目的数据源本质是"外部不可信文本"，风险等级应上调一档看待
- **修复动作**：
  1. 评估升级 ECharts 6（breaking change，需回归 `chartOptions.ts` 与 `useEcharts.ts` 的 option 兼容性）
  2. 升级前先做输入侧兜底：图表文本统一走转义/裁剪，禁止 `formatter` 直接拼 HTML
  3. 把 `npm audit` 纳入 CI 告警（不阻断）
- **预估工作量**：6h ｜ **可自动修复**：否 ｜ **来源**：实测 ｜ **置信度**：high

### RISK-011 定时任务无超时、无重试，异常被吞

- **类别**：PERF ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：`tasks/executor.py:23-59`（异常一律吞掉只记日志，`:56`/`:68`）；`tasks/scheduler.py:168-186` 8 个 job 统一 `max_instances=1, coalesce=True`，无超时与重试；卡死任务靠 `scripts/fix_stuck_tasks.py` 手工兜底
- **影响**：`max_instances=1` 下，一个卡住的采集 job 会让**该 job 永久不再触发**且无告警；失败无重试意味着一次网络抖动就丢一轮采集；问题只能靠人工发现
- **修复动作**：
  1. 为 job 增加单次超时（超过即中断并置任务 failed），与 `fix_stuck_tasks.py` 的判定口径统一
  2. 采集类 job 加有限次重试 + 指数退避（接口层已有重试，job 层补齐）
  3. 失败连续 N 次后写站内信/告警，而不是只写日志
- **预估工作量**：6h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-012 前端 traceId 不上抛，线上排障断链

- **类别**：QUA ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：后端已贯穿 traceId（`main.py:131-161` 写 `X-Trace-Id`，响应体含 `traceId`）；前端 `ApiError` 持有 `traceId`（`request.ts:48,54`），但 `.vue` 文件中 `traceId` **0 命中**
- **影响**：用户报"保存失败"时，前端只弹一句 message，客服与开发无法定位到具体请求；后端结构化日志的能力被浪费
- **修复动作**：
  1. 全局错误提示附 traceId（可折叠/可复制）
  2. 增加"复制诊断信息"入口（traceId + 时间 + 接口 + 用户）
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-013 前端筛选栏与导出逻辑逐页复制

- **类别**：QUA ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：筛选栏在 `ArchiveView.vue:16-34` 与 `system/LogView.vue:15-34` 结构同构但各写一遍，`resetFilters()` 各写一份（`ArchiveView.vue:127-132`、`LogView.vue:145-152`、`MonitorListView.vue:644-656`）；导出组合在 `api/index.ts:113-116`、`:303-306`、`:348-351` 三处重复 `download()+saveBlob()`；页头在 `ArchiveView.vue:3-5` 用组件、`LogView.vue:3-12` 退回手写 div
- **影响**：新增一个列表页 = 再抄一遍筛选栏 + 分页 + 空态 + 导出；同类页面的交互细节会逐渐分叉（同一个"重置"按钮在不同页面行为不同）
- **修复动作**：
  1. 抽 `FilterBar`（按 schema 配置渲染）与 `useFilters`（条件 → params 映射、重置、URL 同步）
  2. 抽 `useDownload()` 统一"请求 → blob → 文件名 → 保存 + exporting 状态"
  3. 统一页头组件，禁止同类页面两套写法
  4. 目标：新增列表页只需写"列定义 + 筛选 schema + 接口"
- **预估工作量**：10h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### RISK-014 仓库根目录混杂非源码资产，存在遗留目录

- **类别**：JUNK ｜ **性质**：风险 ｜ **优先级**：🟡 P2
- **证据**：根目录同时放 `校园舆情分析平台PPT.pptx`、`舆情监控系统-完整说明书.pdf`、`校园舆情分析工作流.png`、`舆情分析概述.md`、`启动.txt`；另有 `code/`（`舆情监控工作流V2.py` + `pyproject.toml` + `uv.lock`，与主工程无关的早期演示）；`backend/storage/` 有 55 个 PDF + 55 个 CSV 运行时产物（已 gitignore 但占本地磁盘与扫描噪音）
- **影响**：新人无法从根目录判断"哪个是入口"；`code/` 里的 `pyproject.toml` 会误导工具链（扫描器把根目录当成有 Python 工程）；运行时产物与源码同级，容易误提交
- **修复动作**：
  1. 建 `docs/`（PPT/PDF/PNG/概述），根目录只留 `README`、`AGENTS`、启动脚本与三个代码目录
  2. `code/` 确认无用后删除（git 历史可恢复），或移到 `docs/legacy/`
  3. `backend/storage/` 保持 gitignore，加一个 `storage/.gitkeep` + README 说明是运行时目录
- **预估工作量**：1h ｜ **可自动修复**：是（移动/删除） ｜ **来源**：静态 ｜ **置信度**：high

### RISK-015 采集是全局串行瓶颈，与"200 并发"目标不匹配

- **类别**：PERF ｜ **性质**：风险 ｜ **优先级**：🟢 P3
- **证据**：`tasks/executor.py:34-47` 采集专用池默认并发 1；`adapters/rate_limit.py:196-224` `GlobalGate` 全局串行；6 个平台按 `:00–:50` 相位排期（`adapters/schedule.py:29-36`），任一时刻仅一个平台在抓
- **影响**：这是**刻意的风控设计**（避免触发平台封禁），不是缺陷；但它决定了"数据新鲜度上限"——6 平台全覆盖一轮至少 1 小时，新增平台会线性拉长周期
- **修复动作**：
  1. 保持串行不变，把"单平台一轮耗时"做成可观测指标（已有 `last_metrics_json`），超标即预警
  2. 按平台数据价值分层排期：高价值平台缩短间隔，长尾平台降频
  3. 明确写入规约：新增平台必须评估"是否突破一轮周期"
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

---

## 五、建议（Suggestion）—— 功能级更优实现方案

> 本节对应需求"为每项功能提出更优实现方式"，聚焦"做什么"，按功能域组织。

### 5.1 核心功能现状与更优方案

| 功能域 | 现状（事实） | 更优做法（做什么） | 主要改进点 |
|---|---|---|---|
| **采集调度** | 6 适配器 + 相位串行 + 令牌桶/配额/冷却/`GlobalGate`；限流全在进程内 | 单机串行保留；把"配额/冷却/并发"抽成可替换的共享状态接口，单机走内存、扩容走 Redis | 解锁横向扩展；新增平台不必重写限流 |
| **手动采集** | 请求内同步抓取入库（ERR-002） | 提交即返回 taskId，抓取走采集线程池，前端轮询 | 请求耗时从数十秒降到毫秒级；避免"假失败真入库" |
| **导入** | 已异步（线程池 + 任务表 + 幂等键 + 行级错误明细）| 保持；补齐"任务超时 + 断点续跑"与"重跑差异对比（本次新增/重复跳过）" | 10 万行场景可观测、可复盘 |
| **分析打分** | 规则打分纯函数 + LLM 复核 + 熔断降级 + `model_version` 标注 | 保持分层；把"规则版本号"写入 `yuqing_analysis`，支持按版本重算与 A/B 对比 | 打分结果可追溯、可回归，换规则不再"黑盒变数" |
| **去重与事件归并** | `dedup_hash`(sha1 四元组) + `uk_post_dedup` + `silence_key` | 保持；为"标题微改/正文截断"类近重复补一层 SimHash 或 MinHash 相似度兜底（阈值可配） | 降低同一事件多平台重复入库 |
| **审核** | 三通道分字段 + 变体归一 + 五档结论 + 审核流水 | 保持；把"白名单/别名表"做成后台可维护并与规则指纹绑定，改词即失效缓存 | 减少"改了词没生效"的排查成本 |
| **统计** | `stats.py` 单点口径 + 日物化 + TTL 缓存 | 保持；补一个"口径自检"定时任务：并发跑物化表与实时查询，差异超阈值告警 | 口径正确性从"靠人守"变成"自动守" |
| **检索** | 倒排（jieba）+ LIKE 回退 + 语义检索（可降级） | 保持；补"检索质量基线集"（20–50 条标注查询），每次改分词/权重都跑一遍 | 检索改动有客观回归标准 |
| **预警** | 分级左闭右开 + 静默期 + 多通道 + 发送日志 + 兜底接收人 | 保持；补"通道健康度看板"（各通道成功率/时延/失败原因 Top），并让失败自动重试可配置 | 从"发得出去"到"知道发得怎么样" |
| **派单与归档** | 状态机 + 时间线 + 归档只读 + 复盘 | 保持；补"超期未处置"自动提醒（复用预警通道） | 闭环从被动变主动 |
| **报表导出** | 异步任务 + Excel/CSV/PDF + 保留期清理 | 保持；导出统一走 `useDownload`，后端统一是"流式 + 上限 + 过期 410" | 前后端各一处实现 |
| **AI 问答** | 真实统计上下文 + 规则化降级 | 保持；把"回答引用了哪些数据"结构化返回，前端可点开原文 | 可解释、可核对 |
| **权限** | JWT + 接口级 RBAC + 前端权限码渲染 | 权限码加进程内 TTL 缓存；超级管理员用通配而非全表查询 | 每请求少 2–3 次查询 |
| **前端列表页** | `usePagedList`+`PagerBar` 已收敛分页，筛选栏/表格/导出仍逐页复制 | 抽 `FilterBar`/`useFilters`/`DataTable`/`useDownload` 四件套 | 新页面成本从"抄 300 行"降到"写配置" |

### 5.2 工程化建议（不属缺陷但收益明确）

- **STR-001 根目录整理**（见 RISK-014）：`docs/` 收纳交付物，`code/` 清退。0.5h，收益是"新人 30 秒看懂仓库"。
- **DEP-001 依赖清单与可选依赖**：`sentence-transformers` 等可选依赖注释在 `requirements.txt:49-59`，这是**正确设计**（NFR-013 要求不阻塞），但应单独拆出 `requirements-optional.txt`，避免读者误以为漏装。1h。
- **JUNK-001 机械扫描的 131 个"孤立文件"为误报**：13 个 `api/v1/*.py` 由 `router.py` 动态挂载；`core/*.py` 是被 `main.py` 间接引用。修复 RISK-002 后可自然消除。0h（随 RISK-002 完成）。
- **QUA-001 死代码**：`PageParams` 未被使用（见 RISK-005）；`response.py` 的 `cursor_page` 是否仍被使用需确认，未用则一并清理。0.5h。
- **QUA-002 后端文件过长的治理口径**：`collect_service.py` 901 行、`ingest_pipeline.py` 的 `:149` 函数超 80 行。不建议为行数而拆，建议按"入库管线阶段"（匹配/打分/建事件/写倒排/审核/预警）拆成 6 个可单测函数——这同时解决"入库链路只能端到端测"的问题。8h。
- **DEP-002 CI 配置**：见 ERR-005。

### 5.3 不建议做的事（避免过度工程）

- 不要为了 NFR-015 的字面要求建一层纯转发的 `repositories/`，只抽被复用的查询（RISK-004）。
- 不要在单机演示阶段上微服务/消息队列；`task` 表 + 线程池已满足 10 万行导入场景。
- 不要把 `langgraph` 引进来"对齐项目名"——当前手写顺序链路在可观测与降级上更简单；如要引入图编排，应先有"多步可中断、可恢复"的真实需求。

---

## 六、依赖与结构健康度

### 6.1 结构事实

| 维度 | 事实 |
|---|---|
| 后端分层 | `api/v1`(13 模块) → `services`(34) → `models`(9 文件/38 表) → `db`；**缺 repositories 层** |
| 循环依赖 | ✅ 未发现 |
| 采集适配器 | 6 个真实平台 + 6 个基础设施件（限流/排期/检索词计划/正文提取/指标/注册表），基类统一承担风控与重试 |
| 前端分层 | `views`(22) / `components`(10) / `composables`(5) / `stores`(2) / `api`(2)；分页、图表、详情抽屉已完成组件化 |
| 重复代码 | 5 组近似重复（2 组测试/脚本、2 组前端列表页、1 组迁移脚本），均在"复制粘贴即可用"的量级，非结构性重复 |
| 产物污染 | `__pycache__` 96 个 `.pyc`、`backend/*.log` 30 个、`backend/storage/` 110 个运行时文件（均已在 `.gitignore`，属本地噪音） |

### 6.2 依赖健康

| 项 | 结论 |
|---|---|
| 后端依赖 | 42 个直接依赖，全部锁定版本；可选依赖正确注释而非强制安装 ✅ |
| 依赖一致性 | 全局环境存在 `transformers` 冲突（环境问题，非项目） ⚠️ |
| 前端依赖 | 12 个直接依赖，锁版本；ECharts 落在受影响区间 ⚠️（RISK-010） |
| 未声明依赖告警 | 机械扫描报 10 个，人工复核多为**间接受测/可选降级**引用（如 `sentence_transformers`），**不成立** |
| 版本管理 | 后端无迁移版本；前端无 lockfile 漂移问题（`package-lock.json` 已入库） |

### 6.3 与规约的偏差清单

| 规约条款 | 偏差 |
|---|---|
| NFR-015 分层（含 repositories） | 未落地（RISK-004） |
| NFR-017 核心逻辑覆盖率 ≥80% | 无法验证：测试受 ERR-001 阻塞，`alert/dispatch/report/cluster/propagation/search/dashboard/stats` 无专门单测 |
| NFR-018 Alembic 迁移 | 未落地（ERR-004） |
| NFR-004 任务不阻塞服务 | 手动采集接口违反（ERR-002） |
| NFR-020 200 并发 | 单进程状态无法支撑多副本（RISK-001） |
| EDGE-007 乐观锁 | ✅ 已实现（`keyword_service.py:85-86/179-180/273-274`），但仅在前端传 `version` 时生效，建议改为强制 |

---

## 七、分阶段行动路线图

### 第 1 批（P0，本周内）

| ID | 事项 | 工作量 | 预期收益 |
|---|---|---|---|
| ERR-001 | 测试库隔离 + 事务回滚 + 业务库拒跑防护 | 4h | 测试可安全重跑，CI 前提就位，彻底摆脱"跑测试=污染演示库" |
| ERR-002 | 手动采集改异步任务 + 前端轮询 | 6h | 请求耗时数十秒 → 毫秒；消除"假失败真入库" |

### 第 2 批（P1，本迭代）

| ID | 事项 | 工作量 | 预期收益 |
|---|---|---|---|
| ERR-003 | `ruff --fix` + 门禁固化 | 0.3h | 质量门禁恢复可信 |
| RISK-002 | 路由改显式注册 + 启动断言 | 1.5h | 接口静默缺失风险消除；孤立文件误报归零 |
| ERR-004 | Alembic 基线 + 17 个脚本版本化 | 8h | 部署可重复；schema 漂移可发现 |
| ERR-005 | ESLint + Vitest + CI 三件套 | 10h | 前端从"无门禁"到"有门禁" |
| RISK-009 | Element Plus/图标按需引入 | 4h | 首屏体积与移动端解析时间下降 |
| RISK-006 | 核心接口 `response_model` + 前端类型生成 | 20h（分批） | 字段改动可编译期发现 |
| RISK-001 | 共享状态接口化（先 Redis 备选，暂不接） | 12h | 为扩容扫清架构障碍 |

### 第 3 批（P2，下个迭代）

| ID | 事项 | 工作量 | 预期收益 |
|---|---|---|---|
| RISK-003 | 权限码缓存 + 全表权限通配 | 3h | 每请求少 2–3 次查询 |
| RISK-005 | 分页参数统一 + 删除死代码 | 3h | 契约一致，减少大 pageSize 攻击面 |
| RISK-007 | 三个巨型组件拆分 | 12h | 可读、可复用、可单测 |
| RISK-008 | 请求取消/去重 + keep-alive key 修正 | 4h | 消除筛选串数据 |
| RISK-011 | job 超时/重试/失败告警 | 6h | 采集不再"静默停摆" |
| RISK-012 | traceId 上抛 + 一键诊断 | 3h | 排障从分钟级到秒级 |
| RISK-013 | `FilterBar`/`useFilters`/`useDownload` 四件套 | 10h | 新列表页成本降一个数量级 |
| RISK-010 | ECharts 6 升级（含输入侧转义兜底） | 6h | 消除 XSS 面 |
| RISK-014 | 根目录整理 + `code/` 清退 | 1h | 仓库自解释 |

### 第 4 批（P3，按需）

`RISK-015` 采集周期可观测与分层排期（3h）、`STR/DEP` 杂项（2h）。

**合计预估**：约 135h（约 17 人日）。若只做第 1+2 批（约 42h / 5 人日），即可消除全部数据安全与扩展性阻塞项。

---

## 八、修复记录

### 批次 1（P0 + 顺带）—— 已完成，2026-10-28

| 条目 | 结论 | 关键改动 |
|---|---|---|
| ERR-001 测试直连业务库 | ✅ resolved | `tests/conftest.py` 在导入 `app.main` **之前**把 `settings.DB_NAME` 切到 `<DB_NAME>_test`（`TEST_DB_NAME` 可覆盖），并硬校验「库名含 test 且不等于业务库」；会话夹具复用 `scripts/init_db.py` 新增的 `init_schema_and_seed(drop=True)`，测试库种子与生产同源 |
| ERR-002 采集同步阻塞 | ✅ resolved | `POST /collect/adapters/{code}/run` 改为「校验 + 登记 `collect_task(queued)` + 投递采集串行池」，立即返回 `{started, async, taskId, status}`；抓取仍走 `run_adapter_task`（保留 `last_run_at`/`last_status` 回写）；前端改轮询 `GET /collect/tasks/{id}`（2s 间隔，上限 10 分钟） |
| ERR-003 ruff 4 项 | ✅ resolved | `ruff check . --fix`，当前 `All checks passed` |

**附带修正**（修复过程中发现，非报告原条目）：

- `test_cookie_export_masks_by_default` 隐式依赖业务库已存在 baidu Cookie —— 正是 ERR-001 的病灶，改为自建 Cookie + `finally` 清理。
- 适配器任务收尾会覆盖入库阶段写入的 `partial` 状态 —— 新增 `_finalize_run_task()`，只补 `finished_at`，不覆盖 `success/partial/skipped`。
- `collect_task` 增补 `skipped` 终态与 `fetched` / `cookieExpired` / `metrics` 字段（供前端轮询展示）。

**验证**（实测）：

| 检查 | 命令 | 结果 |
|---|---|---|
| 静态检查 | `python -m ruff check .` | All checks passed（0 项） |
| 语法编译 | `python -m compileall -q app tests scripts` | exit 0 |
| 前端类型 | `npm run type-check` | exit 0 |
| 后端全量测试 | `python -m pytest -q` | **284 passed / 1 skipped**，运行于 `yuqingfenxi_test`（40 张表），业务库零写入 |

**残余事项**（本批未做，已在路线图中）：

1. 测试仍会把报表文件写入 `backend/storage/`（已 gitignore 的运行时目录）；存储路径尚未参数化，建议后续加 `STORAGE_DIR` 配置并在测试期指向 `tmp_path`。
2. 跑测试的前置条件变成「MySQL 可连接」——测试库自动创建，但服务端仍需可用；CI 需准备 MySQL 服务。
3. `conftest` 首次运行会 drop/create 测试库全部表（约 3 秒），如需并行跑测试需改用 `<DB>_test_<worker>` 分库。

### 批次 2（P1，无需新增依赖）—— 已完成，2026-10-28

| 条目 | 结论 | 关键改动 |
|---|---|---|
| RISK-002 路由动态挂载 | ✅ resolved | `app/api/v1/router.py` 改为 13 个模块显式 import + `include_router`，漏挂从「warning 后静默 404」变成启动即失败；新增 `tests/test_router_mount.py`（模块清单有序断言 + 子路由全部挂载断言） |
| RISK-003 每请求查权限 | ✅ resolved | `core/deps.py` 增加权限码 TTL 缓存（60s）+ `invalidate_permission_cache()`；超管共用一份「全量权限码」缓存（`/auth/me` 契约不变）；角色权限矩阵变更、用户角色/状态变更、删用户均显式失效；新增 `tests/test_permission_cache.py`（3 项） |
| RISK-008 列表请求竞态 | ✅ resolved | `composables/usePagedList.ts` 加请求序号（先发后到的响应直接丢弃，不再覆盖新结果）；`DefaultLayout.vue` keep-alive 的 key 由 `route.fullPath` 改为 `route.name`，带 query 变化不再新占缓存名额 |
| RISK-012 traceId 断链 | ✅ resolved | `api/request.ts` 新增 `withTrace()`，业务码错误、403、5xx、4xx 的提示统一附「追踪码 xxx」，用户截图即可定位后端日志 |

**验证**（实测）：`ruff check` 全通过；`pytest` 全量通过（含新增 5 项）；`npm run type-check` 通过。

**过程中发现并修正**：把超管权限改为「返回空集」会破坏 `/auth/me` 的 `permissions` 契约（`test_api_flow` 立即失败）——已改为「超管共用全量缓存」，契约与性能兼得。这也说明「接口契约必须有测试兜住」这条建议（RISK-006）不是纸面功夫。

### 批次 3（P1/P2 混合）—— 已完成，2026-10-28

| 条目 | 结论 | 关键改动 |
|---|---|---|
| RISK-011 任务无超时/无重试 | ✅ resolved | `tasks/scheduler.py` 新增 `run_job()` 统一执行壳：单次超时（默认 300s，`materialize_stats` 120s、`rebuild_propagation` 900s 等可覆盖）、异常有限重试（超时不重试）、运行态落 `_JOB_STATE` 并由 `job_status()` 暴露 `lastStatus/lastError/lastCostMs`；新增 `TASK_JOB_TIMEOUT_SECONDS` / `TASK_JOB_MAX_RETRY` 配置；新增 `tests/test_job_runner.py`（成功 / 重试后失败 / 超时不阻塞） |
| RISK-014 根目录混杂 | ✅ resolved | 说明书 PDF / PPT / 流程图 / 口述稿移入 `docs/`；早期 LangGraph 教学脚本移入 `docs/legacy-langgraph/`；根目录只留代码、规约、启动脚本与检查报告；README 目录树与引用路径同步 |
| ERR-005 前端无 lint/test/CI | ⚠️ 部分解决 | 已新增 `eslint.config.mjs`（ESLint 9 flat config）、`vitest.config.ts`、`src/composables/usePagedList.spec.ts`（3 项）、`npm run lint/test` 脚本，以及可移植门禁 `scripts/ci.sh`（ruff + pytest + npm ci + lint + type-check + test + build）。**`npm run lint` 在本机无法运行**：npm 镜像存在包文件缺失（`eslint` 内部模块 `shared/assert`、`esutils` 版本 notarget），属环境问题，需在干净环境/CI 执行；`npm run test` 本机可用并通过 |

**验证**（实测）：`ruff check` 全通过；`pytest` 全量通过；`npm run type-check` 通过；`npm run test` 3 passed。

**副产物**：`README.md` 第 5 节重写——原「跑完 pytest 必须清理演示库」的指引已随 ERR-001 失效，现改为「测试跑在独立库，无需清理」，避免后续维护者继续按旧流程操作。

### 批次 4（P1）—— 已完成，2026-10-28

| 条目 | 结论 | 关键改动 |
|---|---|---|
| ERR-004 无版本化迁移 | ✅ resolved | 新增 `backend/alembic.ini`（**纯 ASCII**，避免 Windows 下 configparser 按 GBK 读取报错）、`alembic/env.py`（URL 取自 `settings.database_url` 并转义 `%`，导入 `app.models` 注册元数据）、`alembic/script.py.mako`、基线 `versions/0001_baseline.py`（`create_all(checkfirst=True)`；`downgrade()` 明确不 drop 业务表）；README 固化「新库 init_db + stamp / 已有库 upgrade head」两条路径与「改表必须新增 revision」的规则 |

**验证**（实测，均在独立测试库 `yuqingfenxi_test` 上）：

| 命令 | 输出 |
|---|---|
| `python -m alembic upgrade head` | `Running upgrade -> 0001_baseline` |
| `python -m alembic current` | `0001_baseline (head)` |
| `python -m alembic check` | `No new upgrade operations detected.`（基线 == 模型，漂移检测可用） |

**残留说明**：17 个 `migrate_*` 脚本未逐个改写成 revision——它们已在演示库执行过，硬改成 revision 会引入「重复执行/顺序错乱」风险。正确做法是**此后只加 revision**，旧脚本保留为历史记录（README 已写明）。若要在新环境完全由 alembic 建库，用 `upgrade head` 即可。

---

## 九、剩余待办（未在本次修复范围）

| 条目 | 优先级 | 状态 | 说明 |
|---|---|---|---|
| RISK-001 单进程状态 | P1 | ✅ 已解决 | `core/state.py` 提供 `StateStore` 接口 + 内存/Redis 双实现；验证码已迁入；多 worker + 内存后端启动即告警；`/system/status` 暴露 `stateStore.multiInstanceReady` |
| RISK-006 响应模型 | P1 | ⚠️ 前半完成 | `app/schemas/` + `responses` 声明 + `docs/openapi.json` + 4 项契约测试已落地；**前端 TS 类型生成未做**（需 openapi-typescript，本机 npm 拉不下来） |
| RISK-009 按需引入 | P1 | ⚠️ 前半完成 | 图标白名单已落地（element chunk 1090→961 kB）；**组件级按需引入未做**（需 unplugin-vue-components，同受 npm 阻塞） |
| RISK-007 巨型组件 | P2 | ⚠️ 2/3 | 采集管理已拆为 `CollectManagerDialog.vue`（`MonitorListView` 909→646 行）；`LoginView` 632 行样式外置为 `login-view.css`（941→308 行）；**`KeywordView` 三套手写分页未改**（改动会触及三个页签的 `v-model` 绑定，缺少 UI 回归手段，留作下次带 E2E 时处理） |
| RISK-013 前端四件套 | P2 | ⚠️ 第一步 | `FilterBar` 已抽并被归档中心/操作日志复用；`useFilters`/`DataTable`/`useDownload` 未做（后两者的真实重复度低，优先级下调） |
| RISK-005 分页契约 | P2 | ✅ 决策关闭 | 不批量改 19 个接口（回归风险 > 收益）：`pageSize` 上限统一 200、`/ai/messages` 例外 100 已写入规约第 6 章，`PageParams` 保留为参考实现 |
| RISK-010 ECharts 升级 | P2 | ⏸ 暂不执行 | 6.x 属 breaking change，本项目无浏览器视觉回归手段（图表渲染正确性无法自动判定）；建议先补 E2E 截图比对再做 |
| ERR-005 lint 本机阻塞 | — | ⏸ 环境阻塞 | 本机 npm 镜像包文件缺失（`eslint` 内部模块、`esutils` 版本 notarget），`npm run lint` 需在干净环境/CI 执行 |

### 本轮修复记录（批次 5）

| 条目 | 关键改动 | 证据 |
|---|---|---|
| RISK-001 | `core/state.py`（接口 + 内存 + Redis + 降级）、`captcha_service` 迁移、启动自检、状态接口暴露 | `tests/test_state_store.py` 7 项 + `test_captcha.py` 9 项全通过 |
| RISK-006 | `app/schemas/`、`responses` 声明（`/posts`、`/posts/recycle`）、`scripts/export_openapi.py` | `docs/openapi.json`（125 paths / 43 schemas）、`test_openapi_contract.py` 4 项 |
| RISK-009 | `config/icons.ts`（50 图标白名单）+ `resolveIcon` + `main.ts` 去 `import *` | build 产物 `element` chunk 1090.17 → 960.72 kB |
| RISK-007 | `CollectManagerDialog.vue` 抽出（适配器排期/立即采集/凭据健康）+ `LoginView` 样式外置 | `MonitorListView.vue` 909 → 646 行、`LoginView.vue` 941 → 308 行（`login-view.css` 632 行）；产物含 `LoginView-*.css` 9.61 kB，样式未丢失 |
| RISK-013 | `FilterBar.vue`（字段 schema → 输入/下拉/时间范围） | `ArchiveView`、`system/LogView` 各减 13~14 行模板 |
| RISK-005 | 分页与契约约定写入规约第 6 章 | 规约 v1.36 |

**回归**：`ruff check` 全通过；`pytest` 304 项通过；`npm run type-check` / `npm run test`（3 项）/ `npm run build` 全通过。

---

## 附录

### 附录 A：健康度修正说明

机械扫描原始健康度 30/100，其输入包含大量**已核实为误报**的条目，直接采用会严重失真。修正依据：

| 原始判定 | 数量 | 复核结论 |
|---|---|---|
| 硬编码凭据 P0 | 2 处 | **误报**：`tests/test_cookie_store.py:98` 是测试夹具字符串；`ConfigView.vue:42` 是 `show-password` 属性 |
| 孤立文件 P2 | 131 个 | **误报**：路由由 `router.py` 动态挂载，`core/*` 由 `main.py` 间接引用 |
| 未声明依赖 P1 | 10 个 | **误报**：均为可选降级依赖（`sentence-transformers` 等）或测试间接引用 |
| N+1 查询 P2 | 24 处 | **误报为主**：多为 `for` 循环内的 `db.get` 单条取数（按主键取 1 次），非 N+1；真正需关注的是权限查询（RISK-003）与采集同步（ERR-002） |
| 函数过长 / 嵌套过深 | 17 项 | **成立但降级**：行数本身不是问题，`collect_service`/`ingest_pipeline` 的可测性问题才是（QUA-002） |

修正后：P0 2 项（数据安全 + 请求阻塞）、P1 8 项、P2 13 项、P3 3 项，健康度 **68/100**——扣分主要来自工程化（无 CI/无迁移/测试不可重跑）与前端收敛度，而非业务实现。

### 附录 B：扫描口径与忽略项

- 扫描根目录：`d:\作业\wordspace\langgraph-demo\yuqingfenxi-demo`
- 忽略：`.gitignore` 全部规则 + `.virtual-mouse-audit`（浏览器 profile，含 168MB 缓存文件，首轮扫描的最大噪音源）+ `code/`
- 首次扫描（未排除）健康度 30、P0 1 项，其中 6 个 P1 全部来自 `.virtual-mouse-audit` 内的超大文件与重复 JS——**该目录已 gitignore，不构成项目问题**
- 中间产物：`.project-check/scan-result.json`、`checks-plan*.json`、`checks-result-*.json`

### 附录 C：已执行命令

| 命令 | 退出码 | 结论 |
|---|---|---|
| `python -m ruff check . --statistics`（backend） | 1 | 4 项，可自动修复 |
| `python -m pip check`（backend） | 1 | 全局环境 `transformers` 冲突，非项目缺陷 |
| `npm run type-check`（frontend） | 0 | 0 错误 |
| `npm audit --audit-level=high`（frontend） | 0 | 无 high/critical；1 moderate（echarts XSS） |
| `python -m pytest -q`（backend，初检） | **未执行** | 当时用例直连业务库（ERR-001），已修复 |
| `python -m pytest -q`（backend，修复后） | 0 | 284 passed / 1 skipped，运行于独立测试库 |

### 附录 D：建议的验收方式（修复后如何确认）

1. **每批修复完成后**：`scan_project.py --diff` 对比基线，目标条目须进入 `resolved` 且无新增 `new`/`worsened`。
2. **ERR-001/ERR-005 完成后**：CI 上跑 `ruff + pytest + eslint + vue-tsc + vitest` 全绿，是"可回归"的硬门槛。
3. **ERR-002 完成后**：采集接口 P95 < 200ms，且任务表出现对应 `running → success` 记录。
4. **RISK-009/010 完成后**：`npm run build` 产物对比，`element` chunk 体积下降；`npm audit` 无 moderate 及以上。
