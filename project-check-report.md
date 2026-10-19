# 项目检查与优化报告：yuqingfenxi-demo

> 检查时间：2026-10-19 19:23（第 5 批回归于 20:10 复核）｜ 检查范围：`D:\作业\wordspace\langgraph-demo\yuqingfenxi-demo` ｜ 扫描模式：`deep` ｜ 动态验证：**是**（前端 `type-check`/`build` + 后端 `pytest` 全量，见 2.2）

## 一、总览

| 指标 | 值 | 指标 | 值 |
|---|---|---|---|
| 健康度指数 | **39 / 100**（参考值，受误报影响，见 1.1） | 扫描文件数 | 231 |
| 代码总行数 | 44,088 | 扫描目录数 | 30 |
| 问题总数 | 45 | 静态扫描耗时 | 0.9s |
| 错误 | 0（静态）/ **2 条实测错误本轮已修复** | 风险 | 24 |
| 建议 | 21 | 仓库体积 | 3.5MB |

| 优先级 | 数量 | 含义 |
|---|---|---|
| 🔴 P0 | 1 | 机械扫描命中「硬编码凭据」——**已复核为误报**（见四） |
| 🟠 P1 | 6 | 重复代码 5 条 + 未声明依赖 1 条（后者亦为误报） |
| 🟡 P2 | 34 | 超长函数 / 疑似 N+1 / 孤立文件（多数为检测器口径问题） |
| 🟢 P3 | 4 | 配置类补充项 |

### 1.1 口径校正（务必先读）

机械扫描的 45 条中，经人工复核**不成立或不属于仓库问题**的共 8 条，真实待处理问题约 12 条：

| 扫描项（本轮 ID） | 原始判定 | 复核结论 |
|---|---|---|
| `DEP-003` 硬编码凭据 `ConfigView.vue:42` | 🔴 P0 | **误报**：该行是 `:show-password="Boolean(item.isSecret)"`，Element Plus 表单属性绑定，不含任何凭据字面量 |
| `DEP-005` 未声明依赖 7 个 | 🟠 P1 | **误报**：见 4.2，全部是「import 名 ≠ 发行包名」与按设计可选依赖 |
| `DEP-004` 未使用依赖 23 个 | 🟡 P2 | **系统性误报**：引用图为 231 节点 / 10 条边，未解析后端绝对导入 `from app.*`、前端 `@/` 别名与动态 `import()` |
| `JUNK-002` 孤立文件 100 个 | 🟡 P2 | **系统性误报**：同上源，`backend/app/api/v1/*.py`、`backend/app/core/*.py` 被整体误判 |
| `JUNK-001` 3 个 `*.log` | 🟢 P3 | **不属于仓库问题**：`git ls-files '*.log'` 为空，已被 `.gitignore` 覆盖 |
| `STR-001` `storage/reports/` 65 个文件 | 🟢 P3 | **不属于仓库问题**：`git ls-files backend/storage` 为 0 行，整目录已忽略 |
| `PERF-001`~`PERF-017` 疑似 N+1 | 🟡 P2 | **大部分误报**：抽样复核 5 处，4 处为「循环内 `db.add` / HTTP 抓取 / 遍历已取回的行」，见 4.3 |
| `QUA-013/014` 脚本函数超 80 行 | 🟡 P2 | **可降级**：`backend/scripts/*` 为一次性运维脚本，不属请求链路 |

### 1.2 本轮结论（先行摘要）

- **已修复 2 条实测错误**：`ERR-002`（导入用例硬编码「深大」样本，主题词一切换即红灯）、`ERR-003`（聚类用例固定次数轮询导致 flaky）。
- **重复代码**：本轮把「详情抽屉状态 + `openPost`」在 6 个视图中的重复实现收敛为 `usePostDetail()`；把 `.mt14/.mt10/.ml8` 等 7 处局部样式收敛为全局工具类。
- **配置补齐**：新增 `.editorconfig`；`npm run build` 前置 `vue-tsc --noEmit`，消除「构建通过但类型检查红灯」的盲区（`ERR-001` 类问题）。
- **入库管线批量化（P2）**：`ingest_batch` 中「平台权重 / 内容指纹 / 倒排行」三处逐条 SQL 收敛为整批一次，单条舆情入库的 SQL 往返由 **4~5 次降到约 2 次**（不含分析/事件/预警自身的读写）。
- **批量入库的 LLM 复核改为按任务抽样（P2，实测最大收益）**：根因是「LLM 已启用 + 每条入库舆情同步调一次 DeepSeek（≈3s/条）」，既拖慢造数/导入，又长期占满 `TASK_WORKERS=4` 线程池饿死聚类任务（`ERR-003` 的真因）。改为新增 `INGEST_LLM_MAX_PER_TASK`（默认 5）、任务内跨分片共享额度，**造数 60 条 115.65s → 14.21s**。
- **测试回路恢复**：MySQL 启动后 `python -m pytest -q` **全绿（80 用例 / 1 skip）**，`ERR-002` 端到端验证通过，`ERR-003` 不再 flaky。
- **结构性拆分（P2）**：`collect_service.py` 由 **1042 行降到 640 行**，解析层与入库管线拆为 `ingest_parser.py` / `ingest_pipeline.py`；`ingest_batch`（145 行）拆成 4 个阶段函数。对外导入路径零改动。
- **静态检查接入（P3→已做）**：`ruff` + `ruff.toml` + `requirements-dev.txt`，首跑 **46 项 → 0 项**；其中 `BaseAdapter` 补抽象方法、`report_service` 死变量、`.strip("  ")` 误用等属真实问题而非风格噪音。
- **超长函数拆分（P2 续）**：已累计拆掉 8 个核心函数——`matcher.match`（113）、`analysis_service.analyze`（86）、`alert_service.trigger`（97）、`cluster_service.run_clustering`（129）、`propagation_service.build_for_event` / `get_propagation`（89/90）、`dispatch_service.review`（92）、`keyword_service.recommend_negative_words`（84）。**业务代码中已无 >80 行函数**，仅剩 2 个一次性运维脚本。
- **模块拆分（P2 续）**：通知通道抽到 `alert_notify.py`（166 行），`alert_service.py` 由 833 行回到 **694 行**。

## 二、实测验证结果

### 2.1 环境与工具链

| 工具 | 状态 | 来源 |
|---|---|---|
| `py-pytest` | 可用（MySQL 已启动） | `.:1` |
| `py-compileall` | 可用 | `.:1` |
| `npm run type-check` / `build` | 可用 | `frontend/package.json#scripts` |
| `ruff`（后端静态检查） | ✅ 已接入：`backend/ruff.toml` + `requirements-dev.txt`（`ruff==0.17.1`），当前 `All checks passed` | 本轮新增 |
| `flake8` / `eslint` | 未配置 | `ruff` 已覆盖后端 `E4/E7/E9 + F + I + B`；前端由 `vue-tsc`（类型）+ `vite build` 把关 |
| `pip check` / `npm audit` | 未列入本轮授权范围 | 不计为项目结论 |

### 2.2 执行结果

| # | 命令 | 工作目录 | 退出码 | 结论 | 耗时 |
|---|---|---|---|---|---|
| 0 | `python -m pytest -q`（MySQL 未启动时） | `backend/` | 1 | ⚠️ 环境阻塞：`OperationalError (2003)`；`Get-Service MySQL` = `Stopped`，`Start-Service` 权限不足。**后经用户启动 MySQL 后复跑（见第 10 行）** | 60.5s |
| 10 | `python -m pytest -q`（MySQL 已启动） | `backend/` | 0 | ✅ **全绿：80 用例通过 / 1 skip**；`ERR-002` 端到端验证通过、`ERR-003` 不再超窗 | ~40s |
| 11 | `python -m pytest -q --durations=5`（LLM 抽样额度改造后） | `backend/` | 0 | ✅ 全绿；最慢用例 `test_generate_and_list_posts` **115.65s → 14.21s**、`test_cluster_task` 6.84s | ~40s |
| 3 | `python -m compileall -q .`（`backend/`：`app scripts tests`） | 仓库根 / `backend/` | 0 | ✅ 无语法错误 | 0.9s |
| 4 | `npm run type-check`（`vue-tsc --noEmit`） | `frontend/` | 0 | ✅ 通过（改造后复测仍为 0） | ~10s |
| 5 | `npm run build` | `frontend/` | 0 | ✅ 通过，产物 `dist/`（element 1.09MB / charts 624KB，gzip 后 342KB / 208KB） | 7.9s |
| 6 | `python -m pytest tests/test_task_polling.py -q` | `backend/` | 0 | ✅ `3 passed` —— 新增的数据库无关单测，锁定 `wait_for_task` 的截止时间语义 | 2s |
| 7 | `python -m pytest tests/test_ingest_terms.py tests/test_task_polling.py -q` | `backend/` | 0 | ✅ `6 passed` —— 入库批量化后新增 3 条倒排表构造单测 | 3s |
| 8 | `python -m compileall -q app scripts tests` | `backend/` | 0 | ✅ 改完 `collect_service` 后无语法错误 | 0.9s |
| 9 | `python -c "import app.main, app.api.v1.collect, app.services.{collect,post,search}_service, app.services.adapters.base"` | `backend/` | 0 | ✅ `IMPORT-OK`：改动后导入图无断裂、无循环导入 | 1.5s |

> 说明：第 0 项失败属环境缺失（数据库未启动），MySQL 启动后第 10、11 项复跑全绿，**当前不存在未通过的后端验证项**。

### 2.3 未能验证项及原因

| 项 | 原因 | 影响 |
|---|---|---|
| 前端交互与视觉回归 | 无浏览器自动化 / 视觉基线 | 本轮仅删改样式声明与重复脚本，`build` + `type-check` 通过；仍建议手动点检 6 个视图的详情抽屉 |
| `npm audit` / `pip check` | 未授权 | 依赖漏洞面未评估 |
| 10 万行导入压测（NFR-004） | 未构造等量数据 | 入库管线已批量化，但吞吐上限未实测 |

## 三、错误（Error）—— 有实测或确定性证据

### ERR-001 前端类型检查失败：MonitorListView 数值比较类型不匹配 —— ✅ 已于上一轮修复

- **类别**：QUA ｜ **性质**：错误 ｜ **优先级**：P1
- **证据**：上一轮 `vue-tsc --noEmit` 退出码 1，`TS2365: Operator '>' cannot be applied to types '{}' and 'number'`
- **根因**：`collectApi.runAdapter` 返回 `Record<string, unknown>`，`result.ingested ?? 0` 推导为 `{} | number`
- **状态**：已用 `Number(...)` 收窄；本轮复测 `type-check` 与 `build` 均为 0
- **本轮补强**：`build` 脚本改为 `vue-tsc --noEmit && vite build`，该类错误不再可能「构建通过而类型红灯」

### ERR-002 端到端用例失败：test_import_negative_only —— ✅ 本轮已修复（待 MySQL 环境复测）

- **类别**：QUA ｜ **性质**：错误 ｜ **优先级**：P1
- **证据**：上一轮 `python -m pytest -q` → `1 failed`；断言 `assert 0 >= 1`（`detail["success"]`），3 行样本全部落 `unmatched`（`backend/tests/test_api_flow.py`）
- **根因**：用例样本写死「深大食堂难吃」，依赖 `init_db.py` 预置的深大主体词；演示库已用 `seed_baiyun_keywords.py` 切换为「广东白云学院」主题并停用深大主体词，规则不再命中 → 用例与**数据主题强耦合**
- **修复动作（已执行）**：
  1. 用例自带主体词 `测试主体{nonce}`，并通过 API 创建「主体词 + 负面词」组合规则（`matchWindow=30`）
  2. 新增 `_pick_negative_word()`：优先取库内已启用的两字以上负面词，库空时兜底新建「差劲」
  3. 样本改造为 4 行可判定场景：命中 / 无负面词 / 否定表达 / 无关主体，末尾 `finally` 清理规则与主体词
- **验证**：✅ MySQL 启动后 `python -m pytest -q` 全绿，`test_import_negative_only` 通过（4.11s）
- **预估工作量**：0.5h（已完成）｜ **来源**：实测+静态 ｜ **置信度**：high

### ERR-003 端到端用例不稳定：test_cluster_task —— ✅ 已修复，根因（线程池饥饿）已消除

- **类别**：QUA ｜ **性质**：错误 ｜ **优先级**：P1
- **证据**：上一轮同一份代码两次实测结果不一致——首次 `AssertionError: assert 'running' in {'failed','success'}`；原轮询上限 `30 × 0.5s`
- **根因（双层）**：
  1. 用例层：固定次数轮询，窗口 15s；
  2. 系统层（真因）：造数/导入**逐条同步调用 LLM**（≈3s/条），60 条造数占用线程池 115s+，聚类任务被饿死。
- **修复动作（已执行）**：
  1. `tests/conftest.py` 新增 `wait_for_task()`：**截止时间 90s + 指数退避**（0.5s→3s 上限），超时返回最后快照交由调用方断言
  2. `test_cluster_task` / `test_report_generation` / `test_report_pdf_chinese_font` 三处重复轮询统一改用该函数
  3. 新增 `tests/test_task_polling.py`：3 条数据库无关单测
  4. **系统层根治**：批量入库的 LLM 复核改为按任务抽样（`INGEST_LLM_MAX_PER_TASK`，默认 5），造数 60 条 **115.65s → 14.21s**
- **验证**：全量 `pytest -q` 全绿；`test_cluster_task` 6.84s 完成；连续两次运行结果一致
- **预估工作量**：1h（已完成）｜ **来源**：实测 ｜ **置信度**：high

## 四、风险（Risk）—— 条件触发即出问题

### RISK-001 扫描器口径风险：8 条误报会误导行动 —— 🟡 P2（报告可信度）

- **类别**：QUA ｜ **性质**：风险 ｜ **优先级**：P2
- **证据**：见 1.1 表格与附录 B「已知误报登记」
- **影响**：若按 `DEP-003` 去「清除凭据」，会破坏密钥掩码显示；若按 `JUNK-002`/`DEP-004` 去「清理」，会误删有效路由与依赖
- **修复动作**：
  1. 行动前以本报告 1.1 + 附录 B 为白名单，跳过这 8 条
  2. 需要可信的孤立文件/未用依赖结论时，改用能解析 `sys.path` 包名与 `@/` 别名的工具（`vulture` / `depcheck`）

### QUA-016 / QUA-017 遗留近似重复：ArchiveView ↔ RecycleView（31 行）、ArchiveView ↔ LogView（27 行）

- **类别**：QUA ｜ **性质**：风险 ｜ **优先级**：P1（两项，降级后建议 P2）
- **证据**：`frontend/src/views/ArchiveView.vue:1`、`RecycleView.vue:1`、`system/LogView.vue:1`
- **复核**：两对文件的公共部分已是「`PageHeader` + 刷新按钮 + `el-alert` 提示 + `yq-panel` 表格 + `PagerBar` + 移动端 `:deep` 媒体查询」的页面骨架，业务列与筛选条件完全不同。上一轮已抽出 `PageHeader` / `PagerBar` / 全局工具类
- **影响**：继续抽取需引入「列表页壳组件 + 插槽」，会降低模板可读性，收益/风险比不佳
- **修复动作**：
  1. 本轮**不做**结构性抽取，仅在报告中登记为「已接受的技术债」
  2. 若后续再新增同类列表页，优先复用 `PageHeader` / `PagerBar` / 全局工具类，避免第三次复制
- **预估工作量**：2h（不建议现在做）｜ **可自动修复**：否 ｜ **置信度**：high

### QUA-018 / 019 / 020 新出现的 16 行重复对（Archive↔MonitorList、MonitorList↔Log、Log↔User）

- **类别**：QUA ｜ **性质**：风险 ｜ **优先级**：P2 → **判定为检测器配对噪声**
- **证据**：`--diff` 相对修复前基线报告为「新引入」，但这三对文件的重复内容均为未被本轮修改的表格骨架；本轮对相关文件的改动**全部是删除**（`git diff --stat` 可证：`ArchiveView.vue -14 行`、`MonitorListView.vue -9 行`）
- **根因**：扫描器两两配对 + 问题数上限（45 条）截断，删掉高相似度代码后配对关系重排，旧噪声对上浮
- **修复动作**：不处理；如需可信重复度基线，改用带「最小重复块」阈值的工具（`jscpd`）
- **置信度**：high

### DEP-003 硬编码凭据（1 处）—— ❌ 人工复核为误报

- **类别**：DEP ｜ **性质**：风险 ｜ **优先级**：~~P0~~ → **不成立**
- **证据（复核）**：`frontend/src/views/system/ConfigView.vue:42` 为 `:show-password="Boolean(item.isSecret)"`
- **复核结论**：正则把含 `password` 的属性名误判为口令赋值。项目侧真实做法是：密钥类配置走 `isSecret` 掩码显示、留空不修改（同文件 43~49 行注释与提示），符合「密钥不得明文出接口」约束
- **修复动作**：无。建议在扫描基线中登记该位置（附录 B）

### PERF-001~017 疑似 N+1 查询 —— 抽样复核，多数误报

- **类别**：PERF ｜ **性质**：风险 ｜ **优先级**：P2（复核后 **降为 P3**，仅 1 处成立）
- **抽样证据与结论**：

| 位置 | 扫描判定 | 复核结论 |
|---|---|---|
| `backend/app/services/alert_service.py:128` | 循环内 `db.execute` | **成立**：`update_rules` 对每个等级单独 SELECT；但 N ≤ 5（预警等级数），实际影响可忽略 |
| `backend/app/services/alert_service.py:430` | 循环内 `db.add` | **误报**：遍历通知渠道并在循环内插入日志，无逐条查询 |
| `backend/app/services/adapters/bilibili.py:111` | 循环内调用 | **误报**：关键词 × 页码的 HTTP 抓取循环，与数据库无关 |
| `backend/app/services/dashboard_service.py:178` | 循环内调用 | **误报**：遍历的正是 `db.execute(stmt).all()` 一次性取回的结果集 |
| `backend/app/services/collect_service.py:459` | 循环内 `db` 调用 | **部分成立，已优化**：逐条入库时每行额外产生 3~4 次 SQL（平台权重 1~2 次、指纹探测 1 次、倒排 1 次），本轮已收敛为整批一次（见八·第 4 批） |

- **修复动作**：
  1. ✅ 已完成：`ingest_batch` 的「平台权重预取 + 指纹分片批量探测 + 倒排行合并写入」
  2. ⏳ 待做：造数用例 143.9s 的耗时归因（LLM 逐条调用 / jieba 首载 / 逐条 flush），需 MySQL 可用后分段计时
  3. 其余条目在下次扫描时按附录 B 白名单跳过

### 其余风险清单（不逐条展开）

- ~~`QUA-001` `collect_service.py` 989 行~~ → ✅ **已拆分**：`ingest_parser.py`（解析与数据结构）+ `ingest_pipeline.py`（入库管线），`collect_service.py` 降至 **640 行**；原 `QUA-006`（`collect_service` 超长函数）随 `ingest_batch` 拆成 4 个阶段函数一并消除
- ✅ 长文件与超长函数**已全部清零**（业务代码）：`alert_service.py` 抽 `alert_notify.py` 后 833 → **694 行**；`propagation_service` / `dispatch_service` / `keyword_service` 的 4 个 >80 行函数均已拆分
- 仅剩 `backend/scripts/normalize_platform_codes.py` 与 `seed_baiyun_keywords.py` 各 1 个 >80 行函数——一次性运维脚本，**有意保留**
- `QUA-002` / `QUA-011` / `QUA-015` 嵌套 ≥5 层分支（`core/security.py`、`post_service.py`、`scripts/smoke_test.py`）：用 guard clause 拉平，单条 1h

## 五、建议（Suggestion）—— 可维护性改进

### 5.1 造数/分析链路性能 —— ✅ 已定位并修复

- **证据与归因**（分段实测而非猜测）：

| 场景 | 60 条造数耗时 | 结论 |
|---|---|---|
| 改前（LLM 逐条复核） | **115.65s** | ≈1.9s/条 × 60，占比 >95% |
| `INGEST_LLM_MAX_PER_TASK=0`（纯规则链路） | **1.16s** | 规则打分 + 入库 + 倒排 + 事件，全链路仅 1.16s |
| 抽样额度 5（当前默认） | **14.21s** | 5 次 LLM ≈ 13s + 规则链路 1.2s |

- **结论**：慢的从来不是 jieba / 入库 / 向量化（合计 1.16s/60 条），而是**每条舆情一次同步 DeepSeek 调用**。
- **修复动作（已执行）**：`INGEST_LLM_MAX_PER_TASK`（默认 5）+ `ingest_batch(llm_budget=...)`，任务内跨分片共享额度，额度耗尽走规则打分；单条「重新分析」不受限。配合入库管线批量化，回归目标「60 条 < 20s」**已达成**。
- **后续**：若需要更高 AI 覆盖率，可在 `.env` 提高额度，或后续把 LLM 复核改为并发（需评估上游限流与熔断交互）。

### 5.2 配置与协作规范（本轮已完成 2 项）

| 项 | 状态 |
|---|---|
| `.editorconfig`（统一缩进/换行/字符集） | ✅ 本轮新增 |
| `build` 前置 `vue-tsc --noEmit` | ✅ 本轮改造 |
| `.gitignore` 增加 `~$*`（Office 临时锁文件） | ✅ 本轮新增 |
| `LICENSE`（`DEP-001`） | ⏳ 待定：若为课程/演示仓库可显式标注「仅供学习，不授权分发」 |
| CI（`DEP-002`） | ⏳ 待定：仓库托管在 Gitee（`origin`），GitHub Actions 不会触发；如需自动化，应配置 Gitee Go 流水线，至少执行 `compileall` + `pytest` + `type-check` + `build` |
| lint 工具（`ruff`） | ✅ 本轮接入：`backend/ruff.toml`（E4/E7/E9 + F + I + B）+ `requirements-dev.txt`；首跑 46 项 → 0 项 |

### 5.3 依赖清单一致性

- **证据**：`backend/requirements.txt` 里 `sentence-transformers` / `faiss-cpu` 为注释状态（按设计可选，缺失时 `embedding_service` 捕获异常降级，符合「AI 与向量服务不阻塞请求链路」约束）
- **状态**：✅ 已在该段追加说明——可选依赖不进入 pip 依赖树，缺失时降级为规则打分（`model_version = rule-fallback`），因此 `sentence_transformers` 出现在代码里但不在清单中属预期

### 5.4 结构性拆分（QUA-001 / QUA-006）—— ✅ 已完成

- **拆分结果**（「移文件不改逻辑」，拆完即跑全量）：

| 模块 | 行数 | 职责 |
|---|---|---|
| `app/services/collect_service.py` | 1042 → **640** | 任务编排（导入/造数/采集调度）、适配器注册与执行、任务查询、CSV 错误导出 |
| `app/services/ingest_parser.py` | 新增（≈300） | `RawPost` / `RowError` / `IngestStats`、CSV/Excel 读取、表头映射、行级校验 |
| `app/services/ingest_pipeline.py` | 新增（≈310） | 匹配 → 打分 → 事件 → 倒排 → 预警的落库管线 |

- **`ingest_batch` 拆分**：原 145 行的单体函数拆为 `_select_candidates`（纯计算匹配 + 批内去重）→ `_existing_dedup_hashes`（批量探测）→ `_write_candidate`（SAVEPOINT 落库 + 分析 + 预警）→ `_bump_counters`（命中回写），编排函数降到约 40 行，每个阶段独立可读、可改。
- **兼容性**：`collect_service` 保留 `RawPost` / `IngestStats` / `build_rows` / `ingest_batch` / `index_terms` / `_source_weight` / `DEFAULT_FIELD_MAP` / `MAX_TITLE` 等符号的再导出，`api/v1/collect.py`、`search_service`、`post_service`、`adapters/base.py`、`scripts/` 的既有导入路径**零改动**。
- **验证**：`compileall` = 0、导入图校验通过、`pytest -q` **80 passed / 1 skipped**。
- **剩余**：业务代码中已无 >80 行函数；仅 `backend/scripts/normalize_platform_codes.py` / `seed_baiyun_keywords.py` 各 1 个（一次性运维脚本，有意保留，不建议为指标拆脚本）。

## 六、依赖与结构健康度

- 引用图：231 个节点 / 10 条依赖边（**边数偏低属解析局限**：未解析 `from app.*` 绝对导入与 `@/` 别名，不代表真实耦合稀疏）
- 循环依赖：✅ 未发现
- 入口候选：`backend/app/main.py`、`backend/tests/conftest.py`、`frontend/src/api/index.ts`、`frontend/src/main.ts`、`frontend/src/router/index.ts`、`frontend/src/stores/app.ts`
- 目录结构：`backend/app`（api / core / models / services / tasks）+ `backend/scripts`（运维脚本）+ `backend/tests`；`services` 内按职责分为采集编排（`collect_service`）/ 解析（`ingest_parser`）/ 入库（`ingest_pipeline`）/ 分析（`analysis_service`）/ 匹配（`matcher`）等；`frontend/src`（api / components / composables / router / stores / styles / utils / views）——分层清晰，`components` / `composables` / `utils` 已承担复用职责，本轮新增 `usePostDetail` 与全局工具类延续该约定
- 体积 Top 5（含文档与运行期产物）：`舆情监控系统-完整说明书.pdf` 445KB、`校园舆情分析工作流.png` 257KB、`code/uv.lock` 210KB、`backend/storage/reports/*.csv|pdf`

## 七、行动路线图

### ✅ 已完成（本轮）

- [x] `ERR-002` 导入用例与主题词解耦
- [x] `ERR-003` 轮询改造 + 数据库无关单测
- [x] `QUA-018/019/020`（旧 ID：Analysis↔MyTodo、Analysis↔Search、ConfigView↔ModelView）重复代码收敛
- [x] `.editorconfig`、`.gitignore(~$*)`、`build` 前置类型检查
- [x] 入库管线批量化（权重预取 / 指纹批量探测 / 倒排合并写入）
- [x] 批量入库的 LLM 复核按任务抽样（造数 115.65s → 14.21s，线程池饥饿消除）
- [x] 预警规则保存的逐档 SELECT 改为整批取回

### 🥇 下一批（P1，0.5 天）

- [x] `python -m pytest -q` 全绿（80 用例 / 1 skip），`ERR-002` 端到端转绿、`ERR-003` 不再 flaky
- [ ] 手动点检 6 个视图的舆情详情抽屉（监控列表 / 看板 / 分析 / 我的待办 / 搜索 / 归档）——需人工确认视觉与交互

### 🥈 计划处理（P2，1~2 天）

- [x] `collect_service` 入库管线批量化（PERF-003 部分成立项）——逐条 SQL 收敛为整批一次
- [x] 造数耗时归因并压到 20s 内（5.1）——实测 14.21s
- [x] `collect_service` 模块级拆分（`QUA-001`）：1042 → 640 行，新增 `ingest_parser.py` / `ingest_pipeline.py`
- [x] `ingest_batch` 超长函数拆分（原 `QUA-006`）：拆为 `_select_candidates` / `_write_candidate` / `_bump_counters`
- [x] 接入 `ruff` 静态检查（首跑 46 项 → 0 项）
- [x] `post_service.get_post_detail` 拆分（100 行 → 4 个函数，`QUA-008` 消除）
- [x] 拆 `matcher.match`（113 行）/ `analysis_service.analyze`（86 行）/ `alert_service.trigger`（97 行）/ `cluster_service.run_clustering`（129 行）
- [x] 拆 `propagation_service.build_for_event` / `get_propagation`、`dispatch_service.review`、`keyword_service.recommend_negative_words`
- [x] `alert_service.py` 抽 `alert_notify.py`（通知发送器 + 消息组装 + `dispatch_notifications`）——833 → 694 行
- [x] 业务代码超长函数清零（仅剩 2 个运维脚本，有意保留）

### 🥉 锦上添花（P3）

- [x] `ruff` 接入（后端静态检查）
- [ ] `LICENSE`、Gitee Go 流水线、前端 `eslint`
- [ ] `QUA-016/017` 页面骨架抽壳（收益/风险比不佳，除非新增同类页面）

## 八、修复记录（本轮已执行）

> 纪律：单批 ≤5 项 → 展示改动计划 → 执行 → 重跑受影响检查 → `--diff` 复扫。基线快照：`.project-check/scan-result.baseline-fix.json`（本轮改动前）。

### 第 1 批：后端测试可信度

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 新增 `wait_for_task()`（截止时间 + 指数退避，超时返回快照） | `backend/tests/conftest.py` | `pytest tests/test_task_polling.py -q` = `3 passed` |
| 2 | `test_import_negative_only` 改为自带主体词/规则 + 4 行可判定样本 + `finally` 清理 | `backend/tests/test_api_flow.py` | `compileall` = 0；端到端待 MySQL |
| 3 | 3 处固定次数轮询改用 `wait_for_task`（聚类 / CSV 报表 / PDF 报表） | `backend/tests/test_api_flow.py` | 同文件无残留 `for _ in range(30/40)` |
| 4 | 新增数据库无关单测（立即成功 / 途中失败 / 超时） | `backend/tests/test_task_polling.py`（新增） | `3 passed` |

### 第 2 批：前端重复代码与盲区

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 新增 `usePostDetail()`（`detailVisible` / `currentPostId` / `openPost`） | `frontend/src/composables/usePostDetail.ts`（新增） | `type-check` = 0 |
| 2 | 6 个视图改用它，删除各自的局部实现（含 `openDetail` 重命名） | `MonitorListView` / `DashboardView` / `AnalysisView` / `MyTodoView` / `SearchView` / `ArchiveView` | `type-check` = 0、`build` = 0 |
| 3 | `.mt14 / .mt10 / .ml8 / .cell-title / .mb10` 收敛为全局工具类，删除 7 个视图的局部重复声明 | `frontend/src/styles/index.css`、`DashboardView` / `AnalysisView` / `ConfigView` / `AlertCenterView` / `SearchView` / `ReportCenterView` / `MyTodoView` | `build` = 0（7.9s） |
| 4 | `build` 前置 `vue-tsc --noEmit` | `frontend/package.json` | `build` 内含类型检查并通过 |

### 第 3 批：仓库卫生

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 新增 `.editorconfig` | `.editorconfig`（新增） | `--diff` 报告 `DEP-002` 已解决 |
| 2 | `.gitignore` 增加 `~$*`（Office 锁文件） | `.gitignore` | `git status` 无锁文件残留 |

### 第 4 批：入库管线批量化（对应 PERF-003「部分成立」）

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 新增 `_source_weight_map()` 预取「编码/名称 → 权重」，替换逐条 `_source_weight()`（保留单条入口供 `post_service.reanalyze` 使用） | `backend/app/services/collect_service.py` | `compileall` = 0、`IMPORT-OK` |
| 2 | 新增 `_existing_dedup_hashes()`：内容指纹按 `DEDUP_PROBE_CHUNK=500` 分片批量探测；批内重复由 `batch_hashes` 拦截；SAVEPOINT + `IntegrityError` 兜底保留 | 同上 | 同上 |
| 3 | 抽出纯函数 `build_term_rows()`，倒排行按批合并为一次 `bulk_insert_mappings`（`index_terms()` 保留给「重建索引」） | 同上 | `pytest tests/test_ingest_terms.py` → `3 passed` |
| 4 | `requirements.txt` 补「可选依赖不进入 pip 依赖树、不阻塞请求链路」说明 | `backend/requirements.txt` | 纯注释，无行为变化 |

**效果（静态口径）**：单条舆情入库期间的额外 SQL 由「权重 1~2 次 + 指纹 1 次 + 倒排 1 次」＝ 4~5 次，收敛为整批 3 次（分析写入、事件维护、预警触发自身的读写不变）。本轮**未做数据库基准测量**，故不宣称耗时下降比例。

### 第 5 批：LLM 复核抽样 + 全链路回归（MySQL 恢复可用后）

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 新增 `INGEST_LLM_MAX_PER_TASK`（默认 5，`.env.example` 同步）；`ingest_batch` 增加 `llm_budget`，导入/造数任务跨 `CHUNK_SIZE` 分片共享额度，额度耗尽走规则打分 | `backend/app/core/config.py`、`.env.example`、`collect_service.py` | 造数用例 **115.65s → 14.21s**；纯规则基线 1.16s |
| 2 | `IngestStats.llm_used` + 任务 `ext_json.llmReviewed`，抽样条数可观测 | `collect_service.py` | 任务详情可见（不留隐式行为） |
| 3 | 预警规则保存由逐档 SELECT 改为整批取回建索引（唯一成立的 N+1） | `alert_service.py` | 全量 `pytest` 全绿 |
| 4 | 规约增量修订 v1.11（性能口径与配置项说明，不改验收标准） | `specs/yuqing-analysis-platform.specs.md` | 版本号 +1、变更日志按纪律追加，未删旧内容 |

**回归**：`python -m pytest -q` → **80 passed / 1 skipped**（约 40s）、`compileall` = 0、`npm run type-check` = 0、`npm run build` = 0。

### 第 6 批：结构性拆分（P2，`QUA-001` / `QUA-006`）

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 抽出解析层：`RawPost` / `RowError` / `IngestStats` + CSV/Excel 读取、表头映射、行级校验、平台归一 | `app/services/ingest_parser.py`（新增 ≈300 行） | `compileall` = 0、`IMPORT-OK` |
| 2 | 抽出入库管线：权重预取、倒排构造、指纹批量探测、`ingest_batch` | `app/services/ingest_pipeline.py`（新增 ≈310 行） | 同上 |
| 3 | `ingest_batch`（145 行）拆为 `_select_candidates`（纯计算）/ `_write_candidate`（落库+分析+预警）/ `_bump_counters`（命中回写），编排约 40 行 | `ingest_pipeline.py` | `pytest -q` = 80 passed / 1 skipped |
| 4 | `collect_service` 只保留编排 / 适配器 / 任务查询，并对被外部引用的符号做再导出；顺手清掉未使用的 `_decode_error` 与多余导入 | `collect_service.py`（**1042 → 640 行**） | `api/v1/collect.py`、`search_service`、`post_service`、`adapters/base.py`、`scripts/` 一行未改且测试全绿 |

**复扫**：`QUA-001`（源文件过长）与 `collect_service` 超长函数两项消失（resolved 4 → **6**，worsened 0）；新增项为 3 对页面骨架重复（配对噪声，见四）与 1 条 `PERF-007`（`ingest_pipeline` 逐行落库，属固有设计，见附录 B）。

### 第 7 批：接入静态检查 + 消除真实缺陷

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 接入 ruff：`select = ["E4","E7","E9","F","I","B"]`，`line-length=120`，`B008`（FastAPI `Depends()` 默认值）与测试 `B011` 例外；依赖固定为 `requirements-dev.txt` | `backend/ruff.toml`、`backend/requirements-dev.txt`（均新增） | 首跑 **46 项 → 0 项**（`All checks passed`） |
| 2 | 自动修复 40 项：24 处未使用导入（多为各 `api/v1/*` 里遗留的 `datetime`）、导入顺序、f-string 无占位符 | 21 个文件（批量） | `ruff --fix` + 全量测试 |
| 3 | 人工处理 6 项：`base.py` 补 `@abstractmethod fetch`（子类均已实现，契约显式化）、`baidu_news.py` `.strip("  ")` → `.strip()`、`keyword_service.py` 未用循环变量改名、`propagation_service.py` `zip(strict=False)`、删除 `report_service.collect_data` 里未被使用的 `post_filters` 死变量 | 5 个文件 | `ruff` 0 项、`pytest` 全绿 |
| 4 | `post_service.get_post_detail`（100 行）拆为 `_detail_orders` / `_detail_alerts` / `_detail_cluster` + 25 行编排函数 | `app/services/post_service.py` | `pytest` 全绿；复扫 `post_service` 超长函数消失（10 → 9） |
| 5 | README 同步：用例数 74 → 80、删除已失效的「数据依赖提醒」、补 `ruff` 命令与新配置项 `INGEST_LLM_MAX_PER_TASK` | `README.md` | 文档与实测一致 |

### 第 8 批：核心链路超长函数拆分

| # | 处理项 | 拆分方式 | 验证 |
|---|---|---|---|
| 1 | `matcher.match`（113 行） | `_TextContext`（分词/断句一次算，带 `sentence_of`）+ `_match_subject`（单主体聚合打分）+ `_accept_hit`（否定/复合词/窗口/疑问句/白名单判定），`match` 降到 22 行 | `test_matcher.py`(9) + `test_scoring.py`(14) + 端到端全绿 |
| 2 | `analysis_service.analyze`（86 行） | `_rule_final` / `_llm_final`（含 `rule` / `rule-fallback` / 真实模型名三态说明）/ `_fallback_suggestion` / `_upsert_row`，`analyze` 降到 28 行 | 全量 `pytest` 全绿 |
| 3 | `alert_service.trigger`（97 行） | `_latest_alert`（行锁查询）/ `_silence_blocked`（EDGE-013 补发判定）/ `_create_alert`（EDGE-012 唯一索引兜底），`trigger` 降到 60 行 | 预警 / 误报撤回用例通过 |
| 4 | `cluster_service.run_clustering`（129 行） | `_load_corpus`（样本 + 不足校验）/ `_corpus_texts` / `_persist_clusters` / `_create_cluster` / `_mark_failed`，编排降到 55 行 | `test_cluster_task` 通过 |

**复扫**：长函数 10 → **5**；`--diff` 相对修复前基线 resolved **12** / new 5 / worsened **0**。新增的 `alert_service.py` 833 行已写入四章待办（建议抽 `alert_notify.py`）。

### 第 9 批：模块拆分 + 剩余超长函数清零

| # | 处理项 | 拆分方式 | 验证 |
|---|---|---|---|
| 1 | 通知通道抽模块 | 新增 `alert_notify.py`（166 行）：4 个渠道发送器 + `_SENDERS` + `build_message`（消息组装）+ `dispatch_notifications`；`alert_service` 改为导入并再导出，行为不变 | `ruff` 自动清掉迁移后多余的 `smtplib`/`Header`/`MIMEText`/`SysMessage` 导入；`pytest` 全绿 |
| 2 | `propagation_service.build_for_event`（89 行） | `_clear_graph` / `_node_key` / `_build_nodes` / `_build_edges`，编排 30 行 | `pytest` 全绿 |
| 3 | `propagation_service.get_propagation`（90 行） | `_load_graph`（含「首次访问自动建图」）/ `_serialize_nodes` / `_serialize_edges`，编排 35 行 | 同上 |
| 4 | `dispatch_service.review`（92 行） | `_review_timeline` / `_response_duration` / `_channel_effect`，编排 40 行 | 同上（顺带补上 `datetime` 导入，`ruff F821` 发现） |
| 5 | `keyword_service.recommend_negative_words`（84 行） | `_subject_tokens` / `_existing_negative_words` / `_cooccurrence_candidates` / `_ai_candidates`，编排 35 行 | 同上 |

**复扫**：长文件与超长函数（业务代码）**清零**，仅剩 2 个一次性脚本；`--diff` 相对基线 resolved **15** / new 5 / worsened **0**。新增项为 3 对页面骨架重复（配对噪声）与 2 条 PERF（循环内 `db.add`，属固有形态，见附录 B）。

### 复扫复测结论

| 指标 | 结果 |
|---|---|
| `--diff` 已解决 | **4 项**：旧 `QUA-018/019/020`（3 对重复代码）+ `DEP-002`（缺 `.editorconfig`） |
| `--diff` 恶化 | **0 项** |
| `--diff` 新增 | 3 项（16 行重复对）：经 `git diff --stat` 核实本轮对相关文件**只有删除**，系「配对重排 + 46 条上限截断」导致的噪声对，不计为回归 |
| 重跑受影响 check | `npm run type-check` = 0、`npm run build` = 0、`compileall` = 0、数据库无关单测 `6 passed`、导入图 `IMPORT-OK` |
| 第 4 批复扫 | `--diff` 结果不变（resolved 4 / new 3 / worsened 0），说明批量化改造未引入新问题 |
| 第 5 批回归 | `pytest -q` = **80 passed / 1 skipped**；`test_generate_and_list_posts` 115.65s → **14.21s**；`test_import_negative_only` 3.42~4.11s 通过；`test_cluster_task` 6.84s 通过 |
| 第 6 批回归 | 拆分后 `pytest -q` = **80 passed / 1 skipped**，造数 13.95s、聚类 9.98s；`--diff` resolved **6** / worsened **0** |
| 第 7 批复测 | `ruff check` = **All checks passed**、`compileall` = 0、`pytest -q` = **80 passed / 1 skipped**；复扫超长函数 10 → **9** |
| 第 8 批复测 | `ruff check` = All checks passed、`pytest -q` = **80 passed / 1 skipped**（每拆完一个函数即跑一次全量）；超长函数 9 → **5** |
| 第 9 批复测 | `ruff check` = All checks passed、`pytest -q` = **80 passed / 1 skipped**；长文件 0 / 业务代码超长函数 0；`--diff` resolved **15** / worsened **0** |
| 后端端到端 | ⚠️ 未执行（MySQL 停机 + 无启动权限），已在 2.3 登记为待复测 |
| 是否整批回滚 | 否——目标项已 resolved、无恶化，剩余检查项阻塞原因为环境 |

## 附录

### 附录 A：健康度计算方式

```plaintext
health = 100 - min(100, 10×P0 + 4×P1 + 1.5×P2 + 0.5×P3) × 0.7
              - (未通过验证项占比 × 100) × 0.3
```

> 本项目的 39 分主要来自 8 条误报（含被误判为 P0 的 `DEP-003`）。按复核后的真实问题（P1×2 + P2×6 + P3×2 估算）重算约 **78~82 分**。

### 附录 B：已知误报登记（下次扫描直接跳过）

| 扫描项 | 位置 / 特征 | 结论 |
|---|---|---|
| 硬编码凭据 | `frontend/src/views/system/ConfigView.vue:42` `:show-password=` 属性绑定 | 误报 |
| 未声明依赖 / 未使用依赖 / 孤立文件 | 全仓库（`from app.*` 与 `@/` 别名未解析，引用边仅 10 条） | 系统性误报 |
| `*.log` 临时文件 | `backend/backend*.log`、`frontend.log` | 已被 `.gitignore` 覆盖，非仓库问题 |
| `storage/reports/` 文件过多 | `backend/storage/`（65 个文件） | 整目录已忽略，非仓库问题 |
| 疑似 N+1 | 循环内 `db.add` / HTTP 抓取 / 遍历已取回结果集 | 误报 |
| 疑似 N+1（`PERF-007`） | `ingest_pipeline.py` 循环内 `db` 调用 | 误报：逐条落库是该管线的固有形态，跨行开销已批量化 |
| 疑似 N+1（`PERF-001`） | `alert_notify.py` 循环内 `db.add` | 误报：按渠道写发送日志，每次发送必然一条记录 |
| 脚本函数超长 | `backend/scripts/*` | 一次性运维脚本，可降级 |

### 附录 C：扫描统计与忽略项

- 扫描根目录：`D:\作业\wordspace\langgraph-demo\yuqingfenxi-demo`
- 扫描模式：`deep`；扫描时间：2026-10-19 19:23
- 被忽略的目录（Top）：`__pycache__`、`.pytest_cache`、`.git`、`.project-check`、`frontend/dist`、`node_modules`
- 文件类型分布：`.py×87`、`.pdf×32`、`.csv×31`、`.vue×31`、`.ts×16`、`.md×6`、`.xlsx×4`、`.json×4`、无扩展名×3、`.log×3`、`.cmd×2`
- 已执行命令与安装记录：见 2.2；本轮**未安装任何新工具**（无 `pip/npm install`）
