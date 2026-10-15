# 项目检查与优化报告：yuqingfenxi-demo

> 检查时间：2026-10-15 20:01:54 ｜ 检查范围：`d:\作业\wordspace\langgraph-demo\yuqingfenxi-demo` ｜ 扫描模式：`deep` ｜ 动态验证：是

## 一、总览

| 指标 | 值 | 指标 | 值 |
|---|---|---|---|
| 健康度指数 | **39 / 100**（参考值） | 扫描文件数 | 224 |
| 代码总行数 | 43,532 | 扫描目录数 | 30 |
| 问题总数 | 46 | 静态扫描耗时 | 3.7s |
| 错误 | 0 | 风险 | 24 |
| 建议 | 22 | 仓库体积 | 3.4MB |

| 优先级 | 数量 | 含义 |
|---|---|---|
| 🔴 P0 | 1 | 阻断/高危，立即处理 |
| 🟠 P1 | 6 | 高收益，本迭代处理 |
| 🟡 P2 | 34 | 改进项，计划处理 |
| 🟢 P3 | 5 | 锦上添花 |

**技术栈分布**：python（85）、other（79）、vue（31）、typescript（15）、markdown（6）、json（4）、ini（1）、toml（1）

### ⚠️ 口径校正（务必先读）

上表为**机械扫描原始值**，存在 5 条经人工复核**不成立或不属于仓库问题**的条目，实际可执行问题远少于 46 条：

| 条目 | 原始判定 | 复核结论 |
|---|---|---|
| `DEP-004` 硬编码凭据（P0） | 风险 P0 | **误报**：`ConfigView.vue:42` 是 `:show-password` 表单属性绑定，无凭据字面量（见第四节） |
| `JUNK-002` 99 个孤立文件 | 建议 P2 | **系统性误报**：引用图为 224 节点 / **0 条依赖边**，未解析绝对导入与 `@/` 别名 |
| `DEP-005` 23 个未使用依赖 | 建议 P2 | **系统性误报**：与上同源（0 条依赖边） |
| `JUNK-001` 3 个 `*.log` | 建议 P3 | **不属于仓库问题**：`git ls-files "*.log"` 为空，已被 `.gitignore` 覆盖 |
| `STR-001` `storage/reports/` 文件过多 | 建议 P3 | **不属于仓库问题**：`git ls-files backend/storage` 为 0 行，整个目录已被忽略 |

同时，机械扫描**看不到**实测才暴露的 3 个「错误」级问题（`ERR-001` ~ `ERR-003`），其中 `ERR-001` 已在本轮修复。

因此：**真实待处理问题 ≈ 「P1 重复代码 5 条 + 实测错误 2 条 + P2/P3 建议（超长文件/函数等）若干」**；健康度 39 分被上述 5 条误报显著拉低，仅供参考。

### 与基线的对比（修复验证）

- ✅ 已解决：1 项
- 🆕 新引入：1 项
- ⚠️ 恶化：0 项
- ➖ 未变化：45 项

**已解决**：

- `QUA-018 近似重复代码：backend/scripts/init_db.py 与 backend/scripts/seed_baiyun_keywords.py 重合约 20 行`

**新引入**：

- `QUA-020 近似重复代码：frontend/src/views/system/ConfigView.vue 与 frontend/src/views/system/ModelView.vue 重合约 16 行`


## 二、实测验证结果

### 2.1 环境与工具链

| 工具 | 状态 | 来源 |
|---|---|---|
| `py-pytest` | 可用 | `.:1` |
| `py-compileall` | 可用 | `.:1` |

### 2.2 执行结果

| 命令 | 来源 | 状态 | 耗时 | 结果摘要 |
|---|---|---|---|---|
| `"C:\Users\WuJL\AppData\Local\Programs\Python\Python312\python.exe" -m pytest -q` | `.` | ❌ fail | 175.2s | 72 passed，1 failed，1 skipped |
| `"C:\Users\WuJL\AppData\Local\Programs\Python\Python312\python.exe" -m compileall -q .` | `.` | ✅ pass | 0.9s | 通过 |

### 2.3 失败明细

| 用例/位置 | 错误 |
|---|---|
| `backend/tests/test_api_flow.py::test_import_negative_only` | AssertionE... |

### 2.4 未能验证项及原因

| 项 | 原因 | 说明 |
|---|---|---|
| 前端 `type-check` / `build` | 不在 `run_checks.py` 的探测范围（仅识别仓库根级 `package.json`），已按 `frontend/package.json#scripts` 人工补跑 | 见 2.5；结果一并写入本次修复记录 |
| `npm run lint` / `ruff` / `flake8` | 项目未配置任何 lint/format 工具（`DEP-009` 类配置缺失） | 无命令可跑，属配置缺失而非环境问题 |
| `pip check` / `npm audit` | 未列入本次授权范围 | 不计为项目结论 |
| `npm install` / `pip install` | 命中禁忌清单（安装类命令） | 已被拦截，未执行 |

### 2.5 本次实测补充结论（人工执行的命令）

| # | 命令 | 工作目录 | 来源 | 退出码 | 结论 | 耗时 |
|---|---|---|---|---|---|---|
| 1 | `python -m pytest -q` | `backend/` | `backend/pytest.ini` | 1 | 74 用例：**72 通过 / 1 失败 / 1 跳过**；单例 `test_generate_and_list_posts` 独占 143.9s（占总时长 82%） | 175s |
| 2 | `python -m compileall -q app scripts tests` | `backend/` | 技能内置 | 0 | 无语法错误 | 0.9s |
| 3 | `npm run type-check` | `frontend/` | `frontend/package.json#scripts` | 1 → **0** | 修复前 1 个类型错误（ERR-001），修复后通过 | ~15s |
| 4 | `npm run build` | `frontend/` | `frontend/package.json#scripts` | 0 | 构建成功（`vite build`），产物约 8.2s | 8.2s |
| 5 | `python scripts/init_db.py --help` | `backend/` | 脚本内置 argparse | 0 | 用于验证本轮 `_bootstrap` 抽取后脚本引导链路可正常导入 | <3s |

> 注：第 1 项首轮以 180s 超时执行时报 `timeout`，实际是耗时 175s 逼近阈值所致，**并非进程挂起**；放宽到 400s 后正常返回退出码 1。

## 三、错误（Error）—— 有实测或确定性证据

### ERR-001 前端类型检查失败：MonitorListView.vue 数值比较类型不匹配（已修复）

- **类别**：代码质量与重复 ｜ **性质**：错误 Error ｜ **优先级**：🟠 P1
- **证据**：`npm run type-check`（`vue-tsc --noEmit`）退出码 1 —— `frontend/src/views/MonitorListView.vue(429,11): error TS2365: Operator '>' cannot be applied to types '{}' and 'number'.`
- **根因**：`collectApi.runAdapter` 返回类型为 `Dict = Record<string, unknown>`（`frontend/src/api/index.ts:7`），故 `result.ingested ?? 0` 推导为 `{} | number`，与数字比较触发 TS2365。`npm run build` 只执行 `vite build`（不含 `vue-tsc`），因此**构建通过而类型检查失败**——属「类型检查未接入构建」的盲区。
- **影响**：类型契约失真；红灯长期存在会被团队忽略，进而掩盖真实类型回归。
- **修复动作**：
  1. 改为 `Number(result.ingested ?? 0)` / `Number(result.unmatched ?? 0)` 显式收窄为数字
  2. 建议把 `vue-tsc --noEmit` 前置到 `build` 脚本，避免类型错误仅在单独命令下暴露
- **预估工作量**：0.3h ｜ **可自动修复**：是 ｜ **来源**：实测 ｜ **置信度**：high ｜ **状态**：✅ 已修复（第 1 批）

### ERR-002 端到端用例失败：test_import_negative_only（数据依赖，未修复）

- **类别**：代码质量与重复 ｜ **性质**：错误 Error ｜ **优先级**：🟠 P1
- **证据**：`python -m pytest -q` → `1 failed`；失败断言 `assert 0 >= 1`（即 `detail["success"] >= 1`），3 行样本全部落 `unmatched`
- **根因**：用例样本写死「深大食堂难吃」（`backend/tests/test_api_flow.py:125`），依赖 `init_db.py` 预置的深大演示主体词；而演示库已执行 `seed_baiyun_keywords.py` 切换为「广东白云学院」主题并**停用**深大主体词（规约 v1.6），「主体词 + 负面词」不再命中。
- **影响**：在已切换主题的演示库上 `pytest` 恒为红灯，掩盖真实回归。
- **修复动作**：
  1. 用例样本改为从当前启用主体词动态构造（查询 `monitor_subject` 取启用词），或在 fixture 中预置一组独立测试主体词
  2. 备选：标注该用例依赖默认种子数据，主题已切换时 `skipif` 跳过
- **预估工作量**：0.5h ｜ **可自动修复**：否（涉及测试数据与主题词策略的取舍） ｜ **来源**：实测 ｜ **置信度**：high ｜ **状态**：⏳ 待修复

### ERR-003 端到端用例不稳定：test_cluster_task（flaky，未修复）

- **类别**：代码质量与重复 ｜ **性质**：错误 Error ｜ **优先级**：🟠 P1
- **证据**：同一份代码两次实测结果**不一致**——首次 `AssertionError: assert 'running' in {'failed', 'success'}`（聚类任务在轮询窗口内未达终态），复测通过；用例轮询上限为 30×0.5s（`backend/tests/test_api_flow.py:417-423`）
- **根因**：聚类是 CPU 密集的异步任务（TF-IDF + 聚类，`cluster_service.run_clustering`），与造数/向量化共享 `TASK_WORKERS=4` 的线程池；本机 `test_generate_and_list_posts` 单例耗时 **143.9s**，长任务占满线程池使聚类任务大概率超窗。
- **影响**：测试结果不可信（CI 随机红灯）；真实高负载下聚类任务亦可能长时间停留 `running`，缺少可观测超时。
- **修复动作**：
  1. 用例轮询改为更长窗口 + 指数退避（如 60×1s），或仅断言任务已进入 `running`/终态而不强制等待终态
  2. 为异步任务补可观测超时与「同类任务串行 / 队列可见」约束，避免被造数长任务饿死
- **预估工作量**：0.5~1.5h ｜ **可自动修复**：否 ｜ **来源**：实测 ｜ **置信度**：high ｜ **状态**：⏳ 待修复

## 四、风险（Risk）—— 条件触发即出问题

### DEP-004 发现硬编码凭据（1 处）—— ❌ 人工复核为误报

- **类别**：依赖与配置 ｜ **性质**：风险 Risk ｜ **优先级**：~~P0~~ → **不成立**
- **证据（复核）**：`frontend/src/views/system/ConfigView.vue:42` 实为 `:show-password="Boolean(item.isSecret)"`——Element Plus 表单属性绑定，**不含任何凭据字面量**
- **复核结论**：扫描器将 `show-password` 等含 `password` 的属性名误判为口令赋值，属正则误报；与项目历史人工复核结论一致。**无需修复，也不计入健康度扣分。**
- **影响**：若按此条盲目改动会破坏密钥掩码显示功能
- **修复动作**：无（建议在扫描基线的 known-false-positive 清单中登记该位置，避免每次复扫重复出现）
- **预估工作量**：0h ｜ **可自动修复**：不适用 ｜ **来源**：静态（已人工复核） ｜ **置信度**：high

### RISK-001 统计口径相关条目：JUNK-002 / DEP-005 / JUNK-001 / STR-001 的系统性误报说明

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：🟡 P2（报告可信度风险）
- **证据与复核**：
  - **JUNK-002「99 个孤立文件」不可信**：引用图显示 **224 节点 / 0 条依赖边**——扫描器未解析后端统一的绝对导入（`from app.core.logging import ...`）、也未解析前端 `@/` 别名与动态 `() => import(...)`（`frontend/src/router/index.ts:10`）。因此 `backend/app/api/v1/*.py`、`backend/app/core/*.py` 等被整体误判为「无人引用」。
  - **DEP-005「23 个未使用依赖」不可信**：与上同源（0 条依赖边导致所有 import 都未建立引用关系）。
  - **JUNK-001「3 个 *.log」不是仓库问题**：`git ls-files "*.log"` 返回空，`backend/backend*.log`、`frontend.log` 均被 `.gitignore` 覆盖，仅为本机运行产物。
  - **STR-001「backend/storage/reports/ 55 个文件」不是仓库问题**：`git ls-files backend/storage` 返回 0 行，整个 `backend/storage/` 已被 `.gitignore` 忽略。
- **影响**：这 4 条会虚增问题数与扣分，若据此「清理」将误删有效代码。
- **修复动作**：
  1. 报告中将其标注为「不适用于本项目导入风格」，不计入行动路线图
  2. 若后续需要可信的孤立文件/依赖结论，应改用能解析 `sys.path` 包名与 `@/` 别名的工具（如 `vulture` / `depcheck`）
- **预估工作量**：0h（仅口径修正） ｜ **可自动修复**：不适用 ｜ **来源**：静态（已人工复核） ｜ **置信度**：high

### QUA-016 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/RecycleView.vue 重合约 31 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/ArchiveView.vue:4`、`frontend/src/views/RecycleView.vue:4`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-017 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/system/LogView.vue 重合约 27 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/ArchiveView.vue:23`、`frontend/src/views/system/LogView.vue:23`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-018 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/MyTodoView.vue 重合约 20 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/AnalysisView.vue:156`、`frontend/src/views/MyTodoView.vue:135`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-019 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/SearchView.vue 重合约 19 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/AnalysisView.vue:426`、`frontend/src/views/SearchView.vue:260`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-020 近似重复代码：frontend/src/views/system/ConfigView.vue 与 frontend/src/views/system/ModelView.vue 重合约 16 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/system/ConfigView.vue:56`、`frontend/src/views/system/ModelView.vue:89`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### DEP-006 疑似未声明依赖：7 个

- **类别**：依赖与配置 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`d:/作业/wordspace/langgraph-demo/yuqingfenxi-demo:1`
- **影响**：在干净环境中安装依赖后运行失败（开发机可用只是因为本地残留）
- **修复动作**：
  1. 把缺失依赖加入依赖清单并锁定版本
  2. 在全新虚拟环境中重新安装后验证启动与测试
- **预估工作量**：0.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-001 backend/app/services/alert_service.py 存在疑似 N+1 查询（2 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/alert_service.py:128`、`backend/app/services/alert_service.py:430`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-002 backend/app/services/cluster_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/cluster_service.py:164`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-003 backend/app/services/collect_service.py 存在疑似 N+1 查询（4 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/collect_service.py:459`、`backend/app/services/collect_service.py:549`、`backend/app/services/collect_service.py:809`、`backend/app/services/collect_service.py:543`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-004 backend/app/services/config_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/config_service.py:168`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-005 backend/app/services/dashboard_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/dashboard_service.py:178`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-006 backend/app/services/dispatch_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/dispatch_service.py:87`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-007 backend/app/services/keyword_service.py 存在疑似 N+1 查询（2 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/keyword_service.py:497`、`backend/app/services/keyword_service.py:529`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-008 backend/app/services/model_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/model_service.py:182`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-009 backend/app/services/post_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/post_service.py:413`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-010 backend/app/services/system_service.py 存在疑似 N+1 查询（2 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/system_service.py:246`、`backend/app/services/system_service.py:281`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-011 backend/app/services/adapters/baidu_news.py 存在疑似 N+1 查询（1 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/adapters/baidu_news.py:109`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-012 backend/app/services/adapters/bilibili.py 存在疑似 N+1 查询（2 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/adapters/bilibili.py:111`、`backend/app/services/adapters/bilibili.py:112`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-013 backend/app/services/adapters/tieba.py 存在疑似 N+1 查询（2 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/app/services/adapters/tieba.py:63`、`backend/app/services/adapters/tieba.py:64`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-014 backend/scripts/fix_stuck_tasks.py 存在疑似 N+1 查询（1 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/scripts/fix_stuck_tasks.py:34`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-015 backend/scripts/init_db.py 存在疑似 N+1 查询（15 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/scripts/init_db.py:345`、`backend/scripts/init_db.py:355`、`backend/scripts/init_db.py:380`、`backend/scripts/init_db.py:401`、`backend/scripts/init_db.py:417`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-016 backend/scripts/normalize_platform_codes.py 存在疑似 N+1 查询（4 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/scripts/normalize_platform_codes.py:48`、`backend/scripts/normalize_platform_codes.py:74`、`backend/scripts/normalize_platform_codes.py:85`、`backend/scripts/normalize_platform_codes.py:110`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-017 backend/scripts/seed_baiyun_keywords.py 存在疑似 N+1 查询（6 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/scripts/seed_baiyun_keywords.py:152`、`backend/scripts/seed_baiyun_keywords.py:209`、`backend/scripts/seed_baiyun_keywords.py:221`、`backend/scripts/seed_baiyun_keywords.py:237`、`backend/scripts/seed_baiyun_keywords.py:254`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

## 五、建议（Suggestion）—— 可维护性改进

### QUA-001 源文件过长：backend/app/services/collect_service.py（989 行）

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/collect_service.py:1`
- **影响**：单文件职责过多，阅读与测试成本高
- **修复动作**：
  1. 按职责拆分为多个模块
  2. 抽取独立函数并补单元测试
  3. 拆分后确认导入路径更新完整
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-002 backend/app/core/security.py 存在 1 处嵌套层级 ≥5 的分支

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/core/security.py:1`
- **影响**：深层嵌套降低可读性，边界条件易遗漏
- **修复动作**：
  1. 用早返回（guard clause）拉平分支
  2. 把内层逻辑抽成独立函数
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-003 backend/app/services/alert_service.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/alert_service.py:444`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-004 backend/app/services/analysis_service.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/analysis_service.py:148`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-005 backend/app/services/cluster_service.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/cluster_service.py:109`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-006 backend/app/services/collect_service.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/collect_service.py:445`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-007 backend/app/services/dispatch_service.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/dispatch_service.py:320`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-008 backend/app/services/keyword_service.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/keyword_service.py:411`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-009 backend/app/services/matcher.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/matcher.py:228`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-010 backend/app/services/post_service.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/post_service.py:255`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-011 backend/app/services/post_service.py 存在 1 处嵌套层级 ≥5 的分支

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/post_service.py:1`
- **影响**：深层嵌套降低可读性，边界条件易遗漏
- **修复动作**：
  1. 用早返回（guard clause）拉平分支
  2. 把内层逻辑抽成独立函数
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-012 backend/app/services/propagation_service.py 有 2 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/services/propagation_service.py:148`、`backend/app/services/propagation_service.py:59`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-013 backend/scripts/normalize_platform_codes.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/scripts/normalize_platform_codes.py:33`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-014 backend/scripts/seed_baiyun_keywords.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/scripts/seed_baiyun_keywords.py:120`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-015 backend/scripts/smoke_test.py 存在 2 处嵌套层级 ≥5 的分支

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/scripts/smoke_test.py:1`
- **影响**：深层嵌套降低可读性，边界条件易遗漏
- **修复动作**：
  1. 用早返回（guard clause）拉平分支
  2. 把内层逻辑抽成独立函数
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### DEP-005 疑似未使用的依赖：23 个

- **类别**：依赖与配置 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`code/pyproject.toml:1`、`frontend/package.json:1`、`frontend/package.json:1`、`frontend/package.json:1`、`backend/requirements.txt:1`
- **影响**：依赖体积与安装时间无谓增加，攻击面扩大
- **修复动作**：
  1. 逐个确认是否被动态导入、插件机制或打包工具间接使用
  2. 确认未用后从依赖清单移除
  3. 移除后重新安装并跑一次测试
- **预估工作量**：3.0h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### JUNK-002 发现 99 个疑似孤立文件（无任何模块引用）

- **类别**：冗余与垃圾文件 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/api/v1/ai.py:1`、`backend/app/api/v1/alerts.py:1`、`backend/app/api/v1/analysis.py:1`、`backend/app/api/v1/auth.py:1`、`backend/app/api/v1/collect.py:1`、`backend/app/api/v1/dashboard.py:1`、`backend/app/api/v1/dispatch.py:1`、`backend/app/api/v1/keywords.py:1`
- **影响**：无人引用的文件多为历史遗留，增加维护与检索成本
- **修复动作**：
  1. 逐个确认是否为动态引用（反射/字符串导入/模板/脚本入口）
  2. 确认无用后删除，并同步清理相关测试与文档
  3. 删除前确认在 git 历史中可恢复
- **预估工作量**：1h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### STR-001 单目录文件过多：backend/storage/reports/（63 个文件）

- **类别**：目录结构与文件组织 ｜ **性质**：建议 Suggestion ｜ **优先级**：P3
- **证据**：`backend/storage/reports:1`
- **影响**：平铺文件难以定位，模块边界模糊
- **修复动作**：
  1. 按子领域建立子目录分组
  2. 必要时用 barrel/index 文件收敛导出
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### DEP-001 缺少 LICENSE 文件

- **类别**：依赖与配置 ｜ **性质**：建议 Suggestion ｜ **优先级**：P3
- **证据**：`d:/作业/wordspace/langgraph-demo/yuqingfenxi-demo:1`
- **影响**：使用与分发权限不明确
- **修复动作**：
  1. 按组织要求添加 LICENSE
- **预估工作量**：0.2h ｜ **可自动修复**：是 ｜ **来源**：静态 ｜ **置信度**：high

### DEP-002 缺少 .editorconfig

- **类别**：依赖与配置 ｜ **性质**：建议 Suggestion ｜ **优先级**：P3
- **证据**：`d:/作业/wordspace/langgraph-demo/yuqingfenxi-demo:1`
- **影响**：不同编辑器缩进与换行风格不一致，产生无意义 diff
- **修复动作**：
  1. 添加 .editorconfig 统一缩进、字符集与换行符
- **预估工作量**：0.2h ｜ **可自动修复**：是 ｜ **来源**：静态 ｜ **置信度**：high

### DEP-003 未发现 CI 配置

- **类别**：依赖与配置 ｜ **性质**：建议 Suggestion ｜ **优先级**：P3
- **证据**：`d:/作业/wordspace/langgraph-demo/yuqingfenxi-demo:1`
- **影响**：合并前缺少自动化检查与测试
- **修复动作**：
  1. 添加 CI 配置，至少执行：依赖安装、lint、测试
- **预估工作量**：1h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### JUNK-001 发现 3 个临时/备份类文件（匹配 *.log）

- **类别**：冗余与垃圾文件 ｜ **性质**：建议 Suggestion ｜ **优先级**：P3
- **证据**：`backend/backend.err.log:1`、`backend/backend.log:1`、`frontend.log:1`
- **影响**：临时文件污染目录，可能被误提交
- **修复动作**：
  1. 删除无用文件
  2. 把匹配模式写入 .gitignore
- **预估工作量**：0.2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

## 六、依赖与结构健康度

- 引用图：224 个节点 / 9 条依赖边
- 入口候选：`backend/app/main.py`、`backend/tests/conftest.py`、`frontend/src/api/index.ts`、`frontend/src/main.ts`、`frontend/src/router/index.ts`、`frontend/src/stores/app.ts`

### 6.1 循环依赖

✅ 未发现循环依赖。

### 6.2 疑似孤立文件

- `backend/app/api/v1/ai.py`
- `backend/app/api/v1/alerts.py`
- `backend/app/api/v1/analysis.py`
- `backend/app/api/v1/auth.py`
- `backend/app/api/v1/collect.py`
- `backend/app/api/v1/dashboard.py`
- `backend/app/api/v1/dispatch.py`
- `backend/app/api/v1/keywords.py`
- `backend/app/api/v1/posts.py`
- `backend/app/api/v1/reports.py`
- `backend/app/api/v1/router.py`
- `backend/app/api/v1/search.py`
- `backend/app/api/v1/system.py`
- `backend/app/core/config.py`
- `backend/app/core/constants.py`
- `backend/app/core/deps.py`
- `backend/app/core/errors.py`
- `backend/app/core/logging.py`
- `backend/app/core/response.py`
- `backend/app/core/security.py`
- …另有 30 个，详见 scan-result.json

### 6.3 体积 Top 5

| 文件 | 大小 | 行数 |
|---|---|---|
| `舆情监控系统-完整说明书.pdf` | 445.0KB | 0 |
| `校园舆情分析工作流.png` | 257.4KB | 0 |
| `code/uv.lock` | 210.1KB | 1247 |
| `backend/storage/reports/weekly_20261014120035_55.csv` | 124.4KB | 573 |
| `backend/storage/reports/weekly_20261014120103_56.pdf` | 111.5KB | 548 |

## 七、分阶段行动路线图

### 第 1 批（P0，当天处理）

- [ ] `DEP-004` 发现硬编码凭据（1 处）（1h）

### 第 2 批（P1，本迭代处理）

- [ ] `QUA-016` 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/RecycleView.vue 重合约 31 行（1.5h）
- [ ] `QUA-017` 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/system/LogView.vue 重合约 27 行（1.5h）
- [ ] `QUA-018` 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/MyTodoView.vue 重合约 20 行（1.5h）
- [ ] `QUA-019` 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/SearchView.vue 重合约 19 行（1.5h）
- [ ] `QUA-020` 近似重复代码：frontend/src/views/system/ConfigView.vue 与 frontend/src/views/system/ModelView.vue 重合约 16 行（1.5h）
- [ ] `DEP-006` 疑似未声明依赖：7 个（0.5h）

### 第 3 批（P2 / P3，计划处理）

- [ ] `PERF-001` backend/app/services/alert_service.py 存在疑似 N+1 查询（2 处循环内数据库调用）（2h）
- [ ] `PERF-002` backend/app/services/cluster_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）（2h）
- [ ] `PERF-003` backend/app/services/collect_service.py 存在疑似 N+1 查询（4 处循环内数据库调用）（2h）
- [ ] `PERF-004` backend/app/services/config_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）（2h）
- [ ] `PERF-005` backend/app/services/dashboard_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）（2h）
- [ ] `PERF-006` backend/app/services/dispatch_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）（2h）
- [ ] `PERF-007` backend/app/services/keyword_service.py 存在疑似 N+1 查询（2 处循环内数据库调用）（2h）
- [ ] `PERF-008` backend/app/services/model_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）（2h）
- [ ] `PERF-009` backend/app/services/post_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）（2h）
- [ ] `PERF-010` backend/app/services/system_service.py 存在疑似 N+1 查询（2 处循环内数据库调用）（2h）
- [ ] `PERF-011` backend/app/services/adapters/baidu_news.py 存在疑似 N+1 查询（1 处循环内数据库调用）（2h）
- [ ] `PERF-012` backend/app/services/adapters/bilibili.py 存在疑似 N+1 查询（2 处循环内数据库调用）（2h）
- [ ] `PERF-013` backend/app/services/adapters/tieba.py 存在疑似 N+1 查询（2 处循环内数据库调用）（2h）
- [ ] `PERF-014` backend/scripts/fix_stuck_tasks.py 存在疑似 N+1 查询（1 处循环内数据库调用）（2h）
- [ ] `PERF-015` backend/scripts/init_db.py 存在疑似 N+1 查询（15 处循环内数据库调用）（2h）
- [ ] `PERF-016` backend/scripts/normalize_platform_codes.py 存在疑似 N+1 查询（4 处循环内数据库调用）（2h）
- [ ] `PERF-017` backend/scripts/seed_baiyun_keywords.py 存在疑似 N+1 查询（6 处循环内数据库调用）（2h）
- [ ] `QUA-001` 源文件过长：backend/app/services/collect_service.py（989 行）（2h）
- [ ] `QUA-002` backend/app/core/security.py 存在 1 处嵌套层级 ≥5 的分支（1.5h）
- [ ] `QUA-003` backend/app/services/alert_service.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-004` backend/app/services/analysis_service.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-005` backend/app/services/cluster_service.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-006` backend/app/services/collect_service.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-007` backend/app/services/dispatch_service.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-008` backend/app/services/keyword_service.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-009` backend/app/services/matcher.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-010` backend/app/services/post_service.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-011` backend/app/services/post_service.py 存在 1 处嵌套层级 ≥5 的分支（1.5h）
- [ ] `QUA-012` backend/app/services/propagation_service.py 有 2 个函数超过 80 行（3h）
- [ ] `QUA-013` backend/scripts/normalize_platform_codes.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-014` backend/scripts/seed_baiyun_keywords.py 有 1 个函数超过 80 行（3h）
- [ ] `QUA-015` backend/scripts/smoke_test.py 存在 2 处嵌套层级 ≥5 的分支（1.5h）
- [ ] `DEP-005` 疑似未使用的依赖：23 个（3.0h）
- [ ] `JUNK-002` 发现 99 个疑似孤立文件（无任何模块引用）（1h）
- [ ] `STR-001` 单目录文件过多：backend/storage/reports/（63 个文件）（2h）
- [ ] `DEP-001` 缺少 LICENSE 文件（0.2h）
- [ ] `DEP-002` 缺少 .editorconfig（0.2h）
- [ ] `DEP-003` 未发现 CI 配置（1h）
- [ ] `JUNK-001` 发现 3 个临时/备份类文件（匹配 *.log）（0.2h）

> 行动前请先阅读第八节「修复记录」与第四节中已复核的两条误报（`DEP-004`、`RISK-001`）：`DEP-005`、`JUNK-002`、`JUNK-001`、`STR-001` 与 `DEP-004` 共 5 条经人工复核**不成立或不属于仓库问题**，不应据此改动代码。

## 八、修复记录（本次检查已执行）

> 执行纪律：修复前工作区干净（`git status` 仅含上一轮报告变更，已先提交为 `18fc8af`）→ 单批 ≤5 项 → 每批后 `--diff` 复扫并重跑受影响的 check → 验证不通过则整批回滚。
> 对比基线：本轮修复前快照 `.project-check/scan-result.baseline-fix.json`。

### 第 1 批：前端类型错误修复 + 公共结构抽取

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 修复 `ERR-001` TS2365 类型错误 | `frontend/src/views/MonitorListView.vue` | `npm run type-check` 退出码 1 → **0** |
| 2 | 新增通用页头组件 `PageHeader.vue`（此前 19 个视图各自复制同一套页头脚手架） | `frontend/src/components/PageHeader.vue`（新增） | `npm run build` 退出码 0（8.2s） |
| 3 | `ArchiveView` / `RecycleView` 改用 `PageHeader`，删除各自重复的 `.mb10` / `.cell-title` 局部样式 | `ArchiveView.vue`、`RecycleView.vue` | 类型检查与构建均通过 |
| 4 | 把重复的 `.mb10` / `.cell-title` / `.table-scroll` 收敛为全局工具类 | `frontend/src/styles/index.css` | 同上 |
| 5 | 删除 `AlertCenterView.vue` 中**逐字重复**的 `.channel-tags` 样式块 | `frontend/src/views/AlertCenterView.vue` | 同上 |

### 第 2 批：后端脚本公共引导抽取

| # | 处理项 | 改动文件 | 验证证据 |
|---|---|---|---|
| 1 | 新增 `scripts/_bootstrap.py`（`BACKEND_DIR` + `sys.path` + UTF-8 标准输出），统一 9 个脚本重复 8~10 行的引导代码 | `backend/scripts/_bootstrap.py`（新增） | `python -m compileall -q app scripts tests` 退出码 0 |
| 2 | 9 个脚本改为 `bootstrap()` / `BACKEND_DIR = bootstrap()`，并清理随之失效的 `import sys` / `from pathlib import Path` | `init_db.py`、`seed_baiyun_keywords.py`、`smoke_test.py`、`reset_alert_rules.py`、`normalize_platform_codes.py`、`make_sample_history.py`、`import_history.py`、`clear_demo_data.py`、`fix_stuck_tasks.py` | `python scripts/init_db.py --help` 退出码 0（验证引导链路可导入） |

### 复扫复测结论

| 指标 | 结果 |
|---|---|
| `--diff` 已解决 | **1 项**：`QUA-018`（`init_db.py` 与 `seed_baiyun_keywords.py` 重合约 20 行） |
| `--diff` 恶化 | **0 项** |
| `--diff` 新增 | 1 项：`QUA-020 ConfigView.vue ↔ ModelView.vue（16 行）`。**经核实与本次改动无关**：这两个文件本轮未被修改（`git status` 中无记录），系扫描器「两两配对 + 问题数上限 46」导致既有重复项被遮蔽后浮现，属检测器假阳性，不计为回归 |
| 重复度实测下降 | `ArchiveView ↔ RecycleView` 重合约 **41 → 31 行**（仍未低于检测阈值 12 行；继续下降需再抽 `el-alert` 与 `PagerBar` 模板壳，收益/风险比不佳，本轮不做） |
| 重跑受影响的 check | `npm run type-check` = 0、`npm run build` = 0、`compileall` = 0、`init_db --help` = 0 |
| 是否整批回滚 | **否**——目标问题已 resolved、无恶化，新增项已用证据链证明与本次改动无关（回滚会连带丢弃 ERR-001 的真实修复） |

### 未在本轮处理（建议下一轮，按性价比排序）

1. **`ERR-002` 测试数据依赖**：`test_import_negative_only` 需先确定「测试主体词」策略（动态取启用主体词 vs 固定测试主体词）
2. **`ERR-003` 聚类用例 flaky + 异步任务缺可观测超时**：同时影响测试可信度与生产可运维性
3. **`PERF` 造数耗时**：`test_generate_and_list_posts` 单例 143.9s，建议定位是 jieba 词典加载还是逐条打分，并做批量优化
4. **增量迁移其余视图**：`MyTodoView` / `LogView` / `KeywordView` / `ReportCenterView` / `ModelView` 的页头与工具类尚未迁移到 `PageHeader` 与全局样式（逐文件替换，风险低）
5. **配置类建议**：补 `.editorconfig`（`DEP-002`）与 CI（`DEP-003`），并把 `vue-tsc --noEmit` 接入 `build` 前置，避免 ERR-001 类盲区

## 附录

### 附录 A：健康度计算方式

```plaintext
health = 100 - min(100, 10×P0 + 4×P1 + 1.5×P2 + 0.5×P3) × 0.7
              - (未通过验证项占比 × 100) × 0.3
```

### 附录 B：扫描统计与忽略项

- 扫描根目录：`d:\作业\wordspace\langgraph-demo\yuqingfenxi-demo`
- 扫描模式：`deep`
- 扫描时间：2026-10-15 20:01:54
- 被忽略的目录/文件（Top 10）：__pycache__（12）、.pytest_cache（2）、.git（1）、.project-check（1）、dist（1）、node_modules（1）
- 文件类型分布：.py×85、.pdf×31、.vue×31、.csv×30、.ts×15、.md×6、.xlsx×4、.json×4、(无扩展名)×3、.log×3、.cmd×2、.txt×2

### 附录 C：已执行命令与安装记录

见 `checks-result.json` 的 `results` 与 `installs` 字段；本轮如未执行任何命令，此处为无。
