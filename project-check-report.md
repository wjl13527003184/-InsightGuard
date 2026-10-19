# 项目检查与优化报告：yuqingfenxi-demo

> **检查时间**：2026-10-19（初检 19:23 → 末次复检 21:05，共 9 个修复批次）
> **检查范围**：`D:\作业\wordspace\langgraph-demo\yuqingfenxi-demo` ｜ **扫描模式**：`deep`
> **动态验证**：**是**（后端 `pytest` 全量 + `ruff` + `compileall`；前端 `type-check` + `build`）
> **结论**：静态扫描 36 项中 8 类经复核为误报/非仓库问题；**实测错误 0 项**；剩余全部为「可选优化」或「待人工确认/待决策」。

## 一、总览

| 指标 | 当前值 | 初检值 | 说明 |
|---|---|---|---|
| 健康度指数 | **49 / 100** | 39 | 参考值，受误报拖累；按复核口径约 90（见 1.3） |
| 扫描文件 / 目录 | 279 / 30 | 231 / 30 | 新增 `ingest_parser` / `ingest_pipeline` / `alert_notify` 等模块 |
| 代码行数 | 51,450 | 44,088 | 含 `storage/` 报表与文档；代码本身为重构而非新增功能 |
| 仓库体积 | 4.33MB | 3.5MB | 增长来自运行期报表导出 |
| 问题总数 | 36 | 45 | — |
| 实测错误 | **0** | 2 | `ERR-001/002/003` 均已修复并回归验证 |
| 相对初检基线 | **resolved 15 / worsened 0** | — | `new 5` 为扫描噪声与固有形态（见四） |

| 优先级 | 数量 | 复核后的真实占比 |
|---|---|---|
| 🔴 P0 | 1 | 0（硬编码凭据为误报） |
| 🟠 P1 | 6 | 5（5 对前端页面骨架近似重复，已决定接受） |
| 🟡 P2 | 25 | 约 8（3 处深嵌套 + 5 处真实 N+1） |
| 🟢 P3 | 4 | 2（LICENSE、CI，待决策） |

### 1.1 当前待办（按「是否值得做」排序）

| 类别 | 项 | 说明 |
|---|---|---|
| 🟡 可选优化 | `dispatch_service.create_orders` 逐条 `db.get(YuqingPost)`（最多 500 次） | 真实 N+1，可改一次 `IN` 预取 |
| 🟡 可选优化 | `system_service` 角色列表逐角色 `count` / 授权逐条 `insert` | 真实 N+1，N ≤ 角色数 |
| 🟡 可选优化 | `keyword_service.refresh_hit_counters` 逐主体 `db.get` | 真实 N+1，N ≤ 主体词数 |
| 🟡 可选优化 | `config_service.ensure_defaults` 逐配置项 `select` | 仅启动期执行一次，影响启动耗时 |
| 🟡 可选优化 | 3 处嵌套 ≥5 分支（`core/security.py`、`post_service.py`、`scripts/smoke_test.py`） | 用 guard clause 拉平，可读性收益 |
| ⚪ 接受不处理 | 前端 5 对视图近似重复（31/27/16/16/16 行） | 公共部分已是页面骨架（`PageHeader`+表格+`PagerBar`），继续抽会降低可读性 |
| ⚪ 接受不处理 | 2 个运维脚本各 1 个 >80 行函数 | 一次性脚本，不应为指标拆分 |
| 🔵 待决策 | `LICENSE`、CI 流水线（Gitee Go）、前端 `eslint` | 需求方决定 |
| 🔵 人工确认 | 6 个视图的舆情详情抽屉视觉与交互 | 自动化无法覆盖 |

### 1.2 本轮优化已取得的结果（摘要）

- **测试可信度**：`ERR-002`（用例与演示主题词强耦合）与 `ERR-003`（异步任务轮询 flaky）修复，全量套件 **80 passed / 1 skipped，退出码 0**。
- **性能**：造数 60 条 **115.65s → 14.21s**（归因：逐条同步调用 LLM，实测约 3s/条；改为按任务抽样，新增 `INGEST_LLM_MAX_PER_TASK`）；入库管线把逐条 SQL 收敛为整批一次。
- **可维护性**：`collect_service.py` 1042 → **640 行**、`alert_service.py` 833 → **694 行**；业务代码中 **>80 行函数与 >800 行文件均为 0**；前端 6 个视图的详情抽屉状态收敛为 `usePostDetail()`。
- **工程基建**：接入 `ruff`（46 项 → 0 项）、`.editorconfig`、`build` 前置 `vue-tsc`、`requirements-dev.txt`。

### 1.3 口径校正（务必先读）

机械扫描的 36 条中，**8 类**经人工复核不成立或不属于仓库问题：

| 扫描项 | 原始判定 | 复核结论 |
|---|---|---|
| `DEP-003` 硬编码凭据 | 🔴 P0 | **误报**：`ConfigView.vue:42` 是 `:show-password="Boolean(item.isSecret)"` 属性绑定 |
| `DEP-005` 未声明依赖 7 个 | 🟠 P1 | **误报**：import 名 ≠ 发行包名（`jwt`→PyJWT、`sklearn`→scikit-learn、`pydantic_settings`→pydantic-settings…）+ 按设计可选的 `sentence_transformers` |
| `DEP-004` 未使用依赖 23 个 | 🟡 P2 | **系统性误报**：引用图未解析 `from app.*` 与 `@/` 别名 |
| `JUNK-002` 孤立文件 103 个 | 🟡 P2 | **系统性误报**：同上源，`api/v1/*.py`、`core/*.py` 被整体误判 |
| `JUNK-001` 3 个 `*.log` | 🟢 P3 | **非仓库问题**：已被 `.gitignore` 覆盖，`git ls-files '*.log'` 为空 |
| `STR-001` `storage/reports/` 107 个文件 | 🟢 P3 | **非仓库问题**：整目录已忽略 |
| `PERF-*` 疑似 N+1（18 条中 13 条） | 🟡 P2 | **误报**：循环内 `db.add` / HTTP 抓取 / 遍历已取回结果集 / 脚本 |
| `QUA-*` 脚本超长函数 2 条 | 🟡 P2 | **有意保留**：一次性运维脚本 |

## 二、实测验证结果

### 2.1 环境与工具链

| 工具 | 状态 | 来源 |
|---|---|---|
| `pytest`（80 用例） | ✅ 可用（需 MySQL 已启动） | `backend/pytest.ini` |
| `ruff 0.17.1` | ✅ 已接入 | `backend/ruff.toml`、`backend/requirements-dev.txt` |
| `vue-tsc` / `vite` | ✅ 可用 | `frontend/package.json#scripts` |
| `eslint` / `flake8` | 未接入 | 前端由 `vue-tsc` 把关；后端由 `ruff` 覆盖 |

### 2.2 执行结果（末次复检）

| # | 命令 | 工作目录 | 退出码 | 结论 |
|---|---|---|---|---|
| 1 | `python -m pytest -q` | `backend/` | 0 | ✅ **80 passed / 1 skipped**（跳过项为 `test_cursor_pagination`：数据量不足以触发游标分页） |
| 2 | `python -m ruff check app tests scripts` | `backend/` | 0 | ✅ `All checks passed`（首跑 46 项 → 0） |
| 3 | `python -m compileall -q app scripts tests` | `backend/` | 0 | ✅ 无语法错误 |
| 4 | `npm run type-check`（`vue-tsc --noEmit`） | `frontend/` | 0 | ✅ 通过 |
| 5 | `npm run build`（已内置类型检查） | `frontend/` | 0 | ✅ 通过（7.9s；element 1.09MB / charts 624KB，gzip 342KB / 208KB） |
| 6 | 导入图校验（`app.main` + 5 个下游模块） | `backend/` | 0 | ✅ `IMPORT-OK`，无断裂/循环导入 |

**关键用例耗时**（`--durations`）：造数 `test_generate_and_list_posts` **13.95s**、聚类 `test_cluster_task` **9.98s**、AI 问答降级 `test_ai_ask_fallback` 6.41s、导入过滤 `test_import_negative_only` 3.4s。

### 2.3 未能验证项

| 项 | 原因 | 影响 |
|---|---|---|
| 前端交互与视觉回归 | 无浏览器自动化 / 视觉基线 | 本轮改了 6 个视图的详情抽屉状态与样式归属，需人工点检 |
| 10 万行导入压测（NFR-004） | 未构造等量数据 | 入库已批量化，但吞吐上限未实测 |
| `npm audit` / `pip check` | 未授权 | 依赖漏洞面未评估 |

## 三、错误（Error）

三项实测错误**均已修复并回归验证**，当前无未通过项。

### ERR-001 前端类型检查失败 —— ✅ 已修复

- **证据**：`vue-tsc --noEmit` 退出码 1，`TS2365: Operator '>' cannot be applied to types '{}' and 'number'`（`MonitorListView`）
- **根因**：`collectApi.runAdapter` 返回 `Record<string, unknown>`，`result.ingested ?? 0` 推导为 `{} | number`
- **修复**：`Number(...)` 收窄；并把 `build` 改为 `vue-tsc --noEmit && vite build`，此类错误不再可能「构建通过而类型红灯」
- **验证**：`type-check` = 0、`build` = 0

### ERR-002 导入用例与演示主题词强耦合 —— ✅ 已修复

- **证据**：`test_import_negative_only` 断言 `assert 0 >= 1`（`detail["success"]`），3 行样本全部落 `unmatched`
- **根因**：用例写死「深大食堂难吃」，依赖 `init_db.py` 种子词；演示库已用 `seed_baiyun_keywords.py` 切换到「广东白云学院」主题并停用深大主体词
- **修复**：用例自建主体词 `测试主体{nonce}` + 「主体词 + 负面词」规则（`matchWindow=30`），样本改为 4 行可判定场景（命中 / 无负面词 / 否定表达 / 无关主体），`finally` 清理
- **验证**：MySQL 启动后用例通过（3.4~4.1s）

### ERR-003 聚类用例 flaky —— ✅ 已修复（根因已消除）

- **证据**：同一份代码两次实测结果不一致，`assert 'running' in {'failed','success'}`
- **根因（双层）**：① 用例固定 15s 轮询窗口；② **系统层**——造数/导入逐条同步调用 LLM（≈3s/条）长期占满 `TASK_WORKERS=4` 线程池，饿死聚类任务
- **修复**：① `conftest.wait_for_task()` 改为「截止时间 90s + 指数退避」，3 处重复轮询统一；② 批量入库 LLM 复核改为按任务抽样（`INGEST_LLM_MAX_PER_TASK=5`），造数 115.65s → 14.21s
- **验证**：全量套件全绿，`test_cluster_task` 稳定通过（6.8~10.0s）

## 四、风险（Risk）

### RISK-001 扫描器误报会误导行动 —— 🟡 P2

- **证据**：见 1.3 与附录 B
- **影响**：若按 `DEP-003` 去「清除凭据」会破坏密钥掩码；按 `JUNK-002` / `DEP-004` 去「清理」会误删有效路由与依赖
- **措施**：行动前以 1.3 + 附录 B 为白名单；需要可信的孤立文件/未用依赖结论时改用能解析 `sys.path` 与 `@/` 别名的工具（`vulture` / `depcheck`）

### 真实 N+1（5 处，均为小 N，建议随功能迭代顺手改）

| 位置 | 形态 | N 的量级 |
|---|---|---|
| `dispatch_service.create_orders` | 逐 `post_id` 调 `db.get(YuqingPost, ...)` | ≤ `BATCH_MAX_IDS`（500） |
| `system_service` 角色列表 / 授权 | 逐角色 `count`；逐权限 `insert` | 角色数 / 权限数（个位数~几十） |
| `keyword_service.refresh_hit_counters` | 逐主体 `db.get(MonitorSubject, ...)` | 主体词数 |
| `config_service.ensure_defaults` | 逐配置项 `select`（启动期一次） | 配置项数（约 30） |
| `post_service.batch_action` | 逐条处理（含 `db.get`） | ≤ 500 |

> 其余 13 条 `PERF` 已逐条复核为误报（循环内 `db.add`、HTTP 抓取、遍历已取回结果集、一次性脚本）。

### 前端页面骨架近似重复（5 对）—— 🟡 P1 → 已决定接受

| 文件对 | 重合行数 |
|---|---|
| `ArchiveView` ↔ `RecycleView` | 31 |
| `ArchiveView` ↔ `system/LogView` | 27 |
| `ArchiveView` ↔ `MonitorListView` / `MonitorListView` ↔ `LogView` / `LogView` ↔ `UserView` | 各 16 |

- **复核**：公共部分为「`PageHeader` + 刷新 + `el-alert` + 表格 + `PagerBar` + 移动端 `:deep` 媒体查询」，业务列与筛选各不相同。上一轮已抽出 `PageHeader` / `PagerBar` / 全局工具类
- **判定**：继续抽取需引入「列表页壳组件 + 多个插槽」，可读性下降、收益有限；登记为已接受的技术债
- **约束**：后续新增同类列表页必须复用现有组件与全局工具类，避免第三次复制

### 深嵌套分支（3 处）—— 🟡 P2

`core/security.py`、`post_service.py`、`scripts/smoke_test.py` 各有 ≥5 层嵌套，建议用 guard clause 拉平。

### 配置类待决策 —— 🟢 P3

- `LICENSE`：课程/演示仓库建议显式标注「仅供学习，不授权分发」
- CI：仓库托管在 Gitee，GitHub Actions 不会触发；如需自动化应配置 Gitee Go，至少覆盖 `ruff` + `pytest` + `type-check` + `build`
- 前端 `eslint`：需 `npm i -D` 一套依赖；当前类型检查已覆盖主要错误面

## 五、结构健康度

### 5.1 本轮结构性改造结果

| 模块 | 行数变化 | 职责 |
|---|---|---|
| `services/collect_service.py` | 1042 → **640** | 任务编排、适配器注册与执行、任务查询、错误 CSV 导出 |
| `services/ingest_parser.py` | 新增 ≈300 | `RawPost`/`RowError`/`IngestStats`、CSV/Excel 读取、表头映射、行级校验 |
| `services/ingest_pipeline.py` | 新增 ≈310 | 匹配 → 打分 → 事件 → 倒排 → 预警的落库管线 |
| `services/alert_service.py` | 833 → **694** | 档位规则、静默期、值班轮询、预警查询 |
| `services/alert_notify.py` | 新增 166 | 4 个通知渠道发送器、消息组装、发送日志 |
| 前端 `composables/usePostDetail.ts` | 新增 | 6 个视图共用的详情抽屉状态 |

- **业务代码 >80 行函数：0**；**>800 行文件：0**（仅 2 个一次性脚本仍有 >80 行函数，有意保留）
- **对外接口零改动**：`collect_service` 保留 `RawPost` / `IngestStats` / `build_rows` / `ingest_batch` / `index_terms` / `DEFAULT_FIELD_MAP` 等符号的再导出，`api/v1/collect.py`、`search_service`、`post_service`、`adapters/base.py`、`scripts/` 未改
- **循环依赖**：未发现；引用图 279 节点（边数偏低属解析局限，未解析 `from app.*` 与 `@/` 别名）

### 5.2 目录约定

`backend/app`（api / core / models / services / tasks）+ `backend/scripts`（运维脚本）+ `backend/tests`；`services` 按职责分为采集编排 / 解析 / 入库 / 分析 / 匹配 / 聚类 / 预警 / 通知 / 派单 / 报表。`frontend/src`（api / components / composables / router / stores / styles / utils / views），复用职责明确。

## 六、修复历史（9 个批次）

| 批次 | 主题 | 关键改动 | 验证 |
|---|---|---|---|
| 1 | 后端测试可信度 | `wait_for_task`（截止时间+退避）；导入用例自带主体词/规则；新增 3 条轮询单测 | 3 passed → 全量全绿 |
| 2 | 前端重复代码与盲区 | `usePostDetail()` 收敛 6 个视图；`.mt14/.mt10/.ml8/.cell-title` 收敛为全局工具类；`build` 前置 `vue-tsc` | `type-check` 0 / `build` 0 |
| 3 | 仓库卫生 | `.editorconfig`（新增）、`.gitignore` 增加 `~$*` | 复扫 resolved 4 |
| 4 | 入库管线批量化 | 平台权重预取、指纹分片批量探测（500）、倒排合并写入；抽出纯函数 `build_term_rows` 并加 3 条单测 | 6 passed |
| 5 | LLM 复核抽样 + 全链路回归 | `INGEST_LLM_MAX_PER_TASK=5`（跨分片共享额度）；`IngestStats.llm_used` 可观测；预警等级行整批取回 | 造数 **115.65s → 14.21s**；80 passed |
| 6 | 结构性拆分 | `ingest_parser` / `ingest_pipeline` 抽模块；`ingest_batch`(145) 拆 4 段；`collect_service` 1042 → 640 | 80 passed；resolved 6 |
| 7 | 静态检查接入 | `ruff.toml` + `requirements-dev.txt`；46 项 → 0；修复 `BaseAdapter` 抽象方法、`report_service` 死变量、`.strip("  ")` 误用等 | `ruff` 0 + 全绿 |
| 8 | 核心函数拆分 | `matcher.match`(113)、`analysis.analyze`(86)、`alert.trigger`(97)、`cluster.run_clustering`(129) | 每拆一次跑一次全量 |
| 9 | 模块拆分 + 清零 | 抽出 `alert_notify.py`；拆 `propagation` ×2、`dispatch.review`、`keyword.recommend`；长文件/长函数清零 | `ruff` 0、80 passed、resolved 15 / worsened 0 |

> 每个批次的改动均在提交前跑「`ruff` + `compileall` + `pytest`」，并保留修复前扫描基线（`.project-check/scan-result.baseline-fix.json`）用于 `--diff` 对比。

## 七、后续建议

1. **稳态保障**：把 `ruff` + `pytest` + `type-check` 接入 Gitee Go 流水线，避免回归
2. **性能兜底**：构造 10 万行 CSV 做一次导入压测（NFR-004），确认 `CHUNK_SIZE=200` 与批量化后的吞吐
3. **小步补 N+1**：`dispatch.create_orders` 与 `system_service` 两处收益最明显（批量预取即可）
4. **人工验收**：登录 `admin` → 监控列表造数 → 详情抽屉（6 个入口）→ 派单 → 我的待办 → 报表导出的完整链路

## 附录

### 附录 A：健康度计算方式

```plaintext
health = 100 - min(100, 10×P0 + 4×P1 + 1.5×P2 + 0.5×P3) × 0.7
              - (未通过验证项占比 × 100) × 0.3
```

当前 49 分主要来自 8 类误报（含被误判为 P0 的凭据项）。按复核后的真实问题重算约 **90 分**。

### 附录 B：已知误报登记（下次扫描直接跳过）

| 扫描项 | 位置 / 特征 | 结论 |
|---|---|---|
| 硬编码凭据 | `ConfigView.vue:42` `:show-password=` 属性绑定 | 误报 |
| 未声明依赖 / 未使用依赖 / 孤立文件 | 全仓库（`from app.*`、`@/` 别名未解析） | 系统性误报 |
| `*.log` 临时文件 | `backend/*.log`、`frontend.log` | 已被 `.gitignore` 覆盖 |
| `storage/reports/` 文件过多 | `backend/storage/` | 整目录已忽略 |
| 疑似 N+1：循环内 `db.add` | `alert_notify.dispatch_notifications`、`ingest_pipeline._write_candidate` | 误报：逐条落库是管线固有形态 |
| 疑似 N+1：遍历已取回结果集 | `dashboard_service`、`model_service`、`alert_service.update_rules` | 误报 |
| 疑似 N+1：HTTP 抓取循环 | `adapters/baidu_news`、`bilibili`、`tieba` | 误报：与数据库无关 |
| 脚本超长函数 | `scripts/normalize_platform_codes.py`、`seed_baiyun_keywords.py` | 一次性脚本，有意保留 |

### 附录 C：扫描统计

- 扫描根：`D:\作业\wordspace\langgraph-demo\yuqingfenxi-demo` ｜ 模式 `deep`
- 文件 279（`.py` 91、`.vue` 31、`.ts` 16、`.md` 6、`.pdf` 53、`.csv` 52…）、目录 30、代码行 51,450、体积 4.33MB
- 忽略目录：`__pycache__`、`.pytest_cache`、`.git`、`.project-check`、`frontend/dist`、`node_modules`
- 本轮**未提交**运行期产物：`backend/storage/`、`frontend/dist/`、`*.log`（均已在 `.gitignore`）
