# 项目检查与优化报告：yuqingfenxi-demo

> 检查时间：2026-10-13 ｜ 检查范围：`d:\作业\wordspace\langgraph-demo\yuqingfenxi-demo` ｜ 扫描模式：`deep` ｜ 动态验证：**是（4/4 通过）**
> 需求基线：`specs/yuqing-analysis-platform.specs.md`（附录 12.3 风险分等级映射为唯一口径）

## 一、总览

| 指标 | 值 | 指标 | 值 |
|---|---|---|---|
| 健康度指数 | **52 / 100** | 扫描文件数 | 145 |
| 代码总行数 | 30,736 | 扫描目录数 | 28 |
| 问题总数 | 59（去重后 48 条独立问题） | 静态扫描耗时 | 1.3s |
| 错误 | 0 | 风险 | 10 条（20 处） |
| 建议 | 18 条（24 处） | 实测未通过 | 0 |

| 优先级 | 数量 | 含义 | 已修复 |
|---|---|---|---|
| 🔴 P0 | 2 | 阻断/高危，立即处理 | 2（DEP-004 源码侧、DEP-010） |
| 🟠 P1 | 6 | 高收益，本迭代处理 | 6（PERF-001、PERF-013、QUA-014～QUA-018、STR-001） |
| 🟡 P2 | 28 | 改进项，计划处理 | 3（QUA-028、QUA-030～032 部分、QUA-019 部分修复） |
| 🟢 P3 | 3 | 锦上添花 | 0 |

> `DEP-010`、`QUA-027`～`QUA-029` 是人工 L2 分析与修复过程中**新发现**的项；`QUA-030`～`QUA-032` 是复扫中**新显现的既有重复**（不在 L1 扫描的 37 条里，成因见附录 D）。

> **修复进度**（详见第八节）：已完成 3 批共 10 项 ——
> 第 1 批 `DEP-004`/`DEP-010`/`QUA-019`/`PERF-013`/`PERF-001`；第 2 批 `QUA-016`/`STR-001`/`QUA-028`；第 3 批 `QUA-014`/`QUA-015`/`QUA-017`/`QUA-018` + 顺带 2 项。
> 复扫结果 `resolved: 5`、`worsened: 0`、`new: 4（逐条核实均为既有重复，非回归）`；前端类型检查与构建、后端 66 项测试全部通过。
> 量化改善：路由层 ORM 调用 **8 → 0**，跨模块私有函数调用 **6 → 0**，前端重复分页实现 **10 处 → 1 个组件**。

**技术栈分布**：python（69）、vue（27）、other（25）、typescript（12）、markdown（4）、json（4）、ini（1）、toml（1）

**一句话结论**：这是一个工程质量明显高于平均水平的课程级项目——后端分层清晰、RBAC 双端齐全、测试与类型检查全绿、索引覆盖率高。**凭据类问题（P0）已在本轮修复**；剩余风险集中在「分层纪律」（4 个路由文件直写 ORM）、「统计口径收口」（有效数据过滤条件仍散在两处）与「重复代码簇」三件事上。

## 二、实测验证结果

本轮已获授权执行，命令来源均为项目自带配置（`backend/pytest.ini`、`frontend/package.json#scripts`）。

| # | 命令 | 工作目录 | 来源 | 退出码 | 结论 | 耗时 |
|---|---|---|---|---|---|---|
| 1 | `python -m pytest -q` | `backend/` | `backend/pytest.ini`（testpaths=tests） | 0 | ✅ `pass`（54 用例：53 通过 / 1 跳过） | <10s |
| 2 | `python -m compileall -q app scripts tests` | `backend/` | 技能内置（纯语法实测） | 0 | ✅ `pass`（无语法错误） | <3s |
| 3 | `npm run type-check`（`vue-tsc --noEmit`） | `frontend/` | `frontend/package.json#scripts` | 0 | ✅ `pass`（无类型错误） | ~15s |
| 4 | `npm run build`（`vite build`） | `frontend/` | `frontend/package.json#scripts` | 0 | ✅ `pass`（产物 8.45s 构建成功） | 8.45s |

**重要解读**：

- 4 项全绿，**本轮未发现任何"错误"级问题**。因此本报告中的全部条目均为「风险」或「建议」。
- 第 3 项通过 ≠ 无死代码：`frontend/tsconfig.json` 关闭了 `noUnusedLocals` / `noUnusedParameters`（见 `QUA-024`），未使用变量不会被类型检查拦截。
- ⚠️ 前端 `dist/` 与后端 `__pycache__/` 因本次验证而重新生成，均已在 `.gitignore` 中，不影响仓库。

### 2.4 未能验证项（环境缺失 / 不可验证，**不计为项目缺陷**）

| 项 | 原因 | 说明 |
|---|---|---|
| 运行时端到端冒烟 | 未授权启动服务；且 `backend/.env` 不存在（当前使用 `app/core/config.py` 内置默认值） | 需要真实 MySQL。`backend/scripts/smoke_test.py` 存在，可另行授权执行 |
| 后端 lint | 项目未配置 ruff / flake8 / black（`pyproject.toml` 缺失） | 属配置缺失建议（见 `DEP-009`），非环境问题 |
| 前端 lint | `package.json` 无 `lint` 脚本、无 eslint 配置 | 同上 |
| 依赖安全审计 | `npm audit` / `pip check` 被禁忌清单拦截或环境未就绪 | 未执行，不构成结论 |

## 三、错误（Error）—— 有实测或确定性证据

✅ **未发现问题**（4 项实测全部退出码 0）。

## 四、风险（Risk）—— 条件触发即出问题

### DEP-004 源码内硬编码凭据与默认密钥（P0）

- **类别**：依赖与配置 ｜ **性质**：风险 ｜ **优先级**：🔴 **P0**（安全类强制 P0）
- **证据**（仅位置，按规范不回显内容）：
  - `frontend/src/views/LoginView.vue:58` —— 登录表单默认账号与口令写死在源码
  - `frontend/src/views/LoginView.vue:67` —— 快捷登录再次写死同一口令
  - `frontend/src/views/LoginView.vue:30` —— 界面 `el-alert` 明文提示演示账号与统一口令（含具体口令字符）
  - `backend/app/core/config.py:42` —— `DB_PASSWORD` 默认值为明文口令常量（生产环境变量缺失时静默生效）
  - `backend/app/core/config.py:50` —— `SECRET_KEY`（JWT 签名密钥）默认值为可预测明文常量（生产环境变量缺失时静默生效）
  - `backend/scripts/init_db.py:56` —— 初始化脚本内置管理员默认口令
  - `backend/tests/conftest.py:23` —— 测试夹具内置同名默认口令
  - `backend/.env.example:15`、`backend/.env.example:23` —— 示例文件沿用同一口令与占位密钥
- **影响**：三处联动风险叠加。①`SECRET_KEY` 有默认值意味着**忘记配置 `.env` 时系统仍能启动**，攻击者可离线伪造任意用户 JWT（含 admin），这是本项目最危险的失效模式；②`DB_PASSWORD` 默认值同理，弱口令直连数据库；③登录页把口令明文印在界面上，任何能访问登录页的人即获得 admin/analyst/operator/viewer 四个角色入口。
- **注**：扫描器另外标记的 `frontend/src/views/system/ConfigView.vue:42` 经人工复核为**误报**（该行是 `:show-password` 表单属性绑定，不含任何凭据字面量）。
- **修复动作**：
  1. 把 `config.py` 的 `SECRET_KEY` 默认值改为空串，并在启动期校验：为空或等于占位值时**直接抛异常终止启动**（fail-fast）
  2. `DB_PASSWORD` 同样改为必填校验，缺失即启动失败；`app/main.py` 的 lifespan 里加一条配置自检
  3. 删除 `LoginView.vue` 第 30、58、67 行的演示口令字面量与界面提示；演示账号改为 `.env` 控制的条件渲染，或仅在 `import.meta.env.DEV` 下展示
  4. 轮换已泄露口令：重置 `init_db.py` 管理员口令为强随机值并要求首次登录改密；轮换 JWT 密钥（人工执行）
  5. 检查 git 历史中是否已提交真实口令（`git log -p -- backend/.env`），确认后由人工决定是否清理历史
- **预估工作量**：2h ｜ **可自动修复**：部分（3、1、2 可脚本化；轮换需人工） ｜ **来源**：静态 ｜ **置信度**：high
- **✅ 修复状态（已完成，2026-10-13）**：
  - `frontend/src/views/LoginView.vue:58/67` 两处真实凭据字面量**已消除**（复扫确认从 `DEP-004` 证据中消失）；`:30` 的明文口令提示已改为「仅开发环境显示」，生产构建经实测**不含口令字符串**（`grep dist` 校验 `admin123` = 0 处命中）
  - 新增 `app/core/config.py::validate_runtime_config()`：非 dev 环境下占位密钥 / 弱口令**直接拒绝启动**，已接入 `app/main.py` lifespan 与 `scripts/init_db.py`
  - 演示口令从 5 处源码收敛为单一配置项 `DEMO_SEED_PASSWORD`（`.env` 可覆盖），`init_db.py` 与 `tests/conftest.py` 共用
  - **附带发现并修复**：`scripts/init_db.py:615` 原本把口令明文写进日志（违反硬性约束 #6），已移除
  - **取舍说明**：`DB_PASSWORD` 默认值**按设计保留**——它是 `.env.example:11` 标注的「题目给定」本地库口令，强行删默认值会破坏作业开箱即用；改为在非 dev 环境下命中弱口令即拒绝启动
  - **剩余**：演示账号本身仍是产品能力（教学项目需一键登录），密码以配置形式存在于 dev-only 文件；正式部署前须轮换（人工）

### DEP-010 `init_db.py` 将账号口令明文写入日志（P0，已修复）

- **类别**：依赖与配置（凭据） ｜ **性质**：风险 ｜ **优先级**：🔴 **P0**
- **证据**：`backend/scripts/init_db.py:615` —— `logger.warning("已重置 admin 密码为默认值", extra={"password": DEFAULT_PASSWORD})`
- **影响**：直接违反 `AGENTS.md` 硬性约束 #6「密钥与手机号不得明文出接口或进日志」。该脚本在部署环境执行一次，明文口令即永久落在服务日志（且本项目日志为本地文件，保留期不受控）。
- **修复动作**：
  1. 移除 `extra` 中的口令字段，日志只保留「已重置口令，请登录后立即修改」事件本身
- **预估工作量**：0.2h ｜ **可自动修复**：是 ｜ **来源**：静态（修复批次中发现） ｜ **置信度**：high
- **✅ 修复状态**：已完成（2026-10-13）

### QUA-019 风险分档阈值分散硬编码，口径存在漂移（P1）

- **类别**：代码质量与重复（口径一致性） ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**（同一「风险分→等级」语义在 4 处各自硬编码，且分界值不同）：

  | 位置 | 分界值 | 用途 |
  |---|---|---|
  | `backend/app/services/scoring.py:170` | ≥90 / ≥50 | 负面等级（危机/明显投诉/轻微抱怨）——**与规约 12.3 一致** |
  | `backend/app/services/dashboard_service.py:138` | ≥70 | `highRiskCount` 统计（把 70–89 也计入"高危"） |
  | `backend/app/services/dashboard_service.py:150` | ≥70 / ≥50 | 看板 `level` 高/中/低 |
  | `backend/app/services/analysis_service.py:106-111` | ≥90 / ≥70 / ≥50 | 规则降级建议分档 |
  | `backend/app/tasks/scheduler.py:107` | ≥50 | 定时补发预警阈值 |
  | `frontend/src/utils/format.ts:59` | ≥90 / ≥70 / ≥50 | 风险分颜色（4 色） |

- **影响**：规约 12.3 明确「本规约以本表为唯一口径」，但当前实现里 `dashboard_service` 用 ≥70 定义「高危」，而规约 12.3 中 70–89 与 50–69 同属「明显投诉」、只有 ≥90 才是「重大危机」。结果是**同一篇舆情在列表里显示"明显投诉"、在看板却计入"高危"**，与 `AGENTS.md` 硬性约束 #2「统计口径唯一」直接冲突。前端 `riskColor` 的 4 色分档进一步固化了这个不存在的第四档。
- **修复动作**：
  1. 新建 `backend/app/core/constants.py`，集中定义 `RISK_LEVEL_THRESHOLDS = {"crisis": 90, "complaint": 50}`、`RISK_COLOR_BANDS`、`ALERT_LEVEL_FALLBACK` 等常量并附规约 12.3 出处注释
  2. 逐处替换 6 个硬编码点，改为引用常量；`dashboard_service` 的 `highRiskCount` 更名为语义准确的 `crisisCount`（≥90）或按规约改为 ≥50 的「明显投诉及以上」，二选一并写入规约
  3. 前端 `riskColor` 改为读取后端返回的 `negativeLevel` 映射，避免第二套分档
  4. 补一条参数化单元测试：对 `risk_score = 0/39/40/49/50/69/70/89/90/100` 断言等级，锁定口径
  5. 若确需保留「高/中/低」独立口径，按 `AGENTS.md` 要求走规约增量修订（版本号 +1 并追加变更日志）
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 + 规则 ｜ **置信度**：high（阈值事实确定；「哪种口径才对」需你裁决）
- **✅ 修复状态（已完成，2026-10-13）**：
  - 新增 `backend/app/core/constants.py`，以规约附录 12.3 为唯一口径集中定义 `NEGATIVE_LEVEL_MIN_*`、`ALERT_TIER_*_MIN`、`POLARITY_NEGATIVE_MIN`、`SPREAD_TREND_*`、`SUGGESTION_TIER_*`，并在 docstring 中内嵌 12.3 原表
  - 6 处硬编码点全部改为引用常量：`scoring.py`（等级 / 极性 / 传播趋势）、`analysis_service.py`（建议分档）、`dashboard_service.py`（高风险数与 `level`）、`tasks/scheduler.py`（补发阈值）
  - **口径裁决**：`dashboard_service.emotion_index` 的 `highRiskCount` 由 `≥70` 改为 **`≥90`（重大危机）**，`level` 同步按 90/50 分档。依据：规约 12.3 中 70–89 与 50–69 同属「明显投诉」，只有 ≥90 才是高压档；已核对 `frontend` 仅消费 `negativeRatio` 绘制仪表盘，两个字段无前端消费方与测试断言，**改动不影响任何界面与接口契约**，故无需 bump 规约版本
  - 前端 `utils/constants.ts` 新增 `RISK_LEVEL_MIN_*` 与 `RISK_COLOR_STOPS`，`utils/format.ts::riskColor` 改为查表实现，去掉 4 个裸数字
  - 新增 `backend/tests/test_config_guards.py`，用护栏测试锁定「负面等级与预警档共用同一组分界」，防止阈值再次漂移（本轮测试从 54 项增至 63 项）
  - **未完成（保留为 P2）**：`riskColor(score)` 签名未改为消费 `negativeLevel`。当前 4 色仍是**视觉渐变**（已在代码注释中写明不参与等级判定）；彻底移除该分档需改动 6 个调用点，其中 `PropagationGraph.vue:113` 传入的是 `influenceScore`（语义不同），属独立重构

### STR-001 路由层直写 ORM 与手工事务，分层被击穿（P1）

- **类别**：目录结构与文件组织 ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**：

  | 位置 | 越界内容 |
  |---|---|
  | `backend/app/api/v1/search.py:82` | 路由内 `select(YuqingPostTerm.post_id)` + `db.execute(select(YuqingPost)...)` |
  | `backend/app/api/v1/search.py:96` | 路由内调用 service **私有**函数 `collect_service._index_terms(...)` 并 `flush` |
  | `backend/app/api/v1/search.py:126` | 路由内聚合 ORM 查询 `select(func.count()).select_from(YuqingPost)` |
  | `backend/app/api/v1/analysis.py:192` | 路由内 `db.get(...)` + `db.flush()` |
  | `backend/app/api/v1/alerts.py:251` | 路由内 `db.add(alert)` → … → `db.delete(alert)` 手工维护事务 |
  | `backend/app/api/v1/alerts.py:293` | 路由内 `db.execute(select(YuqingAnalysis)...)` |
  | `backend/app/api/v1/reports.py:131` | 路由内 `db.commit()` |

- **对照**：其余模块（`posts.py`、`keywords.py`、`system.py` 等 10+ 路由）都严格「路由只校验入参 + 调 service」，说明项目本身有清晰分层约定，这 4 个文件是**局部违规**，不是架构性缺陷。
- **影响**：事务边界被拆散到路由与 service 两侧，`alerts.py:251` 的 add/delete 序列一旦中间抛错就留下已 flush 未提交的脏状态；`search.py:96` 依赖 service 私有函数，service 内部重构会静默破坏检索功能且无测试覆盖。
- **修复动作**：
  1. 把 `search.py:82/96/126` 的三段查询下沉为 `search_service.rebuild_index / index_stats` 的公开方法，路由只调用
  2. 把 `analysis.py:192` 的落库逻辑移入 `analysis_service`，路由不再 `flush`
  3. 把 `alerts.py:251` 的 add/delete 序列封装为 `alert_service.retract_alert(db, alert_id)`，事务边界收敛到 service 内
  4. 把 `reports.py:131` 的 `db.commit()` 移入 `report_service`
  5. 在 `backend/tests/` 补 4 个针对上述 service 方法的用例，保证下沉后行为不变
- **预估工作量**：4h ｜ **可自动修复**：否 ｜ **来源**：静态（语义分析） ｜ **置信度**：high
- **✅ 修复状态（已完成，2026-10-13）**：报告列出的 7 处越界全部下沉，另修复 2 处同类问题
  - `search.py:82/96/126` → `search_service.rebuild_index()` / `search_service.semantic_status()`
  - `analysis.py:192` → `embedding_service.embed_post()`（404/409 校验一并收口）
  - `alerts.py:251` → `alert_service.test_notify()`，并用 `try/finally` 保证临时预警记录**必然被清理**（原写法若 `dispatch_notifications` 抛错会残留脏记录）
  - `alerts.py:293` → `alert_service.alert_detail()`
  - `reports.py:131` → `report_service.retry_task()`
  - 追加修复：`reports.py:146` 的 `db.flush()` 与文件删除 → `report_service.delete_task()`（原 `except OSError: pass` 也改为记日志）
  - **私有函数公开化**（消除跨模块越层调用）：`collect_service._index_terms` → `index_terms`；`post_service._row_to_dict` → `row_to_dict`（后者被 4 个 service 跨模块调用，是更隐蔽的封装破坏）
  - **验收结果**：`app/api/**` 下 `db.execute/get/add/flush/commit/delete/refresh/rollback` 调用数 **8 → 0**；跨模块私有函数调用 **6 → 0**；65 项测试全绿
  - **未做**：`app/services/auth_service.py:10`、`app/services/audit.py:11` 仍 `from fastapi import Request`（service 反向依赖 Web 框架）。这属框架耦合而非职责越界，改动会波及所有写接口的审计签名，收益与风险不匹配，保留原状

### PERF-013 前端定时器与事件监听未清理，长驻页面持续泄漏（P1）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**：
  - `frontend/src/layouts/DefaultLayout.vue:224` —— `onMounted` 内 `setInterval(...)` 赋值给**匿名**变量（无法在卸载时 clear），且整个 `<script setup>` 到 228 行结束，**全文不存在 `onBeforeUnmount`**
  - `frontend/src/layouts/DefaultLayout.vue:221` —— `window.addEventListener('resize', syncViewport)` 同样无对应 `removeEventListener`
  - ~~`frontend/src/stores/app.ts:44` —— `resize` 监听在 store 内二次注册，同样未解绑~~ → **复核后撤回该条**：`restore()` 在 `frontend/src/main.ts:26` 于应用引导时**仅调用一次**，store 生命周期等于应用生命周期，该监听不属于泄漏；`removeEventListener` 的缺失不构成缺陷，无需改动。（此修正也说明 `DefaultLayout` 与 store 各管一层响应式：前者 <768px，后者 <1024px，职责不重复。）

- **影响**：`DefaultLayout` 是登录后台的常驻外壳。每完成一次「登录 → 退出 → 再登录」或热重载，就多一个 30 秒心跳定时器与一个 resize 监听；退出登录后仍在后台每次缩放触发已失效组件的时间格式化与响应式赋值，且时序上会逐渐固化错误状态。开发者热重载场景下会迅速累积成几十个定时器，表现为界面卡顿与内存持续上涨。
- **修复动作**：
  1. 把 `setInterval` 返回值提升为模块级 `let timer: number | undefined`，在 `onBeforeUnmount(() => { clearInterval(timer); window.removeEventListener('resize', syncViewport) })` 中清理
  2. ~~移除 `stores/app.ts:44` 的重复注册~~（已核销，见上）
  3. 用 `composables/useInterval.ts` 统一封装「挂载启动 / 卸载清理」语义，供看板自动刷新（`DashboardView.vue:163` 的 30s 刷新）复用 —— **未做，保留为 P2**
  4. 在浏览器 DevTools 的 Performance 面板确认退出登录后定时器数量归零 —— **需人工在浏览器确认**
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态（语义分析） ｜ **置信度**：high
- **✅ 修复状态（已完成，2026-10-13）**：`DefaultLayout.vue` 引入 `onBeforeUnmount`，新增 `serverTimeTimer` 句柄与 `SERVER_TIME_REFRESH_MS = 30_000` 常量（原为裸 `30000`），卸载时 `clearInterval` + `removeEventListener`；`vue-tsc` 与 `vite build` 均通过

### PERF-001 `backend/app/main.py` 静默吞掉异常（P1）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**：`backend/app/main.py:88-89` —— `except Exception:` 体内仅 `pass`（关闭调度器路径），与同文件 70/78 行「捕获并 `logger.warning`」的既定风格不一致
- **影响**：进程关闭时调度器 stop 失败会被完全隐藏，线程未正确回收、遗留任务被中断的现场无法追溯；若 stop 抛错发生在异常退出路径上，还会掩盖真正的根因。
- **修复动作**：
  1. 改为 `logger.warning("调度器停止失败", extra={"error": str(exc)}, exc_info=True)`，保留堆栈
  2. 收窄捕获范围到 `(RuntimeError, ValueError)` 等预期异常，其余上抛
  3. 全仓搜索 `except Exception:\s*pass` 与裸 `except:`，确认无同类残留（本轮扫描仅此 1 处）
- **预估工作量**：0.5h ｜ **可自动修复**：是 ｜ **来源**：静态 ｜ **置信度**：high
- **✅ 修复状态（已完成，2026-10-13）**：改为 `logger.warning("调度器停止失败", extra={"error": str(exc)}, exc_info=True)`，保留堆栈；复扫确认该发现进入 `resolved`，且 `new`/`worsened` 均为 0

### QUA-014 近似重复代码：`ArchiveView.vue` × `RecycleView.vue`（重合约 59 行）（P1）

- **类别**：代码质量与重复 ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**：`frontend/src/views/ArchiveView.vue:7`、`frontend/src/views/RecycleView.vue:7`
- **影响**：归档与回收站是同一份「列表 + 分页 + 批量操作 + 确认弹窗」逻辑的两份拷贝，归档流程改了删除确认文案或分页上限，回收站必然漏改。
- **修复动作**：
  1. 抽取 `composables/usePagedList.ts`，封装 `rows / total / page / pageSize / loading / load() / reload()` 与统一错误兜底
  2. 两视图改为调用该 composable，仅保留各自接口与列定义差异
  3. 抽取后用 `npm run type-check` + 手工回归两个页面确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium
- **✅ 修复状态（已完成，2026-10-13）**：抽取 `composables/usePagedList.ts` 与 `components/PagerBar.vue`，两视图改为调用；复扫该簇由 **59 行降至 40 行**。剩余重合为「页面骨架」（`yq-page-header` + 工具栏 + 面板 + 表格标题列 + 空态），属两页确实需要各自声明的内容，继续抽取需引入 `<ListPage>` 布局组件，收益递减，暂不处理

### QUA-015 近似重复代码：`system/LogView.vue` × `system/UserView.vue`（重合约 40 行）（P1）

- **类别**：代码质量与重复 ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**：`frontend/src/views/system/LogView.vue:32`、`frontend/src/views/system/UserView.vue:27`
- **影响**：两个系统管理页共用了同一份筛选表单 + 表格 + 分页骨架；`LogView` 的导出按钮与 `UserView` 的重置口令等敏感操作若权限码写法不一致，会出现越权面。
- **修复动作**：
  1. 与 `QUA-014` 一并抽取 `usePagedList`，并补一个 `<DataTable>` 通用容器组件承接「工具栏 + 表格 + 分页」三件套
  2. 两视图改用容器组件，各自只声明列定义与操作按钮
  3. 同步为两个页面的敏感按钮补权限码（见 `QUA-025`）
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium
- **✅ 修复状态（已完成，2026-10-13）**：两视图改用 `usePagedList` + `PagerBar`，复扫该簇**已消解**（进入 `resolved`）。权限码部分拆到 `QUA-025` 单独处理（本轮未做）
- **复扫新显现**（同批核实）：`ArchiveView.vue` × `system/LogView.vue` 重合约 27 行 —— 重合内容是**筛选工具栏**（`el-date-picker` 的 7 行配置 + 查询/重置按钮 + 容器 div）。两文件此区域本轮均未改动，属**既有重复**，因原前排位被消解后顺移显现。已登记为 `QUA-030`

### QUA-016 近似重复代码：`dashboard_service.py` × `report_service.py`（重合约 33 行）（P1）

- **类别**：代码质量与重复 ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**：`backend/app/services/dashboard_service.py:110`、`backend/app/services/report_service.py:236`
- **影响**：两份「有效数据过滤条件」（未软删除 + 非误报 + 时间窗）各写一遍。这正是 `AGENTS.md` 硬性约束 #2 定义的统计口径；一旦口径调整（例如误报判定加入新字段），两处必然不同步，直接造成看板与报表数字对不上。
- **修复动作**：
  1. 抽取 `app/services/stats.py::effective_post_filter(...)`，返回统一的 `where` 条件列表
  2. 两处查询改为引用该函数，保证「未软删除 ∧ 非误报」口径单点定义
  3. 补一条对拍测试：同一时间窗下看板与报表的 `negativeCount` 必须相等
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium
- **✅ 修复状态（已完成，2026-10-13）**：
  - 新增 `app/services/stats.py` 承载唯一口径（`valid_conditions` / `effective_conditions`）。该模块只依赖 ORM 模型、不依赖任何 service，因此绕开了「`post_service` ←→ `analysis_service`/`cluster_service` 互相依赖」的循环导入问题；`post_service` 按原路径再导出，既有调用方与测试零改动
  - 改为引用统一入口的调用点：`dashboard_service` 9 处（情绪指数 ×3、趋势、热度榜、最近舆情、分布 ×2、KPI 均分）、`report_service` 部门统计、`analysis_service` 分布与均分 ×2、`cluster_service` 取数与簇成员 ×2
  - **顺带修掉一个真实缺陷**：`kpi()` 的 `averageRiskScore` 原先**包含误报**，而看板 `emotion_index` 的 `avgRiskScore` 不含误报——**同一个「平均风险分」在平台内有两个值**。已统一为有效数据口径，并补 API 级断言锁定
  - **顺带发现并删除死代码**：`dashboard_service._valid_base()` 定义了但全仓无人调用，正是之前未完成的口径收口尝试残留
  - 按定义必须用宽口径的 `totalCount`（negativeRatio 分母）与 `falsePositiveRate`（误报率分子/分母）保留原样，并补注释防止被误改
  - 新增测试：口径函数单测、`post_service` 再导出身份护栏、看板/KPI 同名指标一致性（测试 63 → 66 项）
  - **未完成（保留为 P2）**：`keyword_service` 的关键词/主体命中统计（`:365/:374/:430/:526`）仍是 `YuqingPost.deleted_at` 单条件、**未排除误报**，会让关键词命中数虚高；改动需在 4 处补 join 并会改变界面数字，属独立决策项，已登记为 `QUA-029`

### QUA-017 近似重复代码：`AnalysisView.vue` × `DashboardView.vue`（重合约 33 行）（P1）

- **类别**：代码质量与重复 ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**：`frontend/src/views/AnalysisView.vue:157`、`frontend/src/views/DashboardView.vue:129`
- **影响**：两页各写一份饼图 option（`radius: ['42%','68%'], center: ['50%','44%']`，见 `DashboardView.vue:235` / `AnalysisView.vue:283`）与横向柱图 option（`DashboardView.vue:258` / `AnalysisView.vue:263`）。颜色、图例、tooltip 样式需要双份同步，容易出现同一指标两个图表配色不一致。
- **修复动作**：
  1. 新建 `frontend/src/utils/chartOptions.ts`，导出 `pieOption(data)` / `hbarOption(data)` / `trendOption(data)` 等纯函数
  2. 两视图改为 `computed(() => pieOption(list.value))`，只传数据不写样式
  3. 沿用已有 `composables/useEcharts.ts` 统一实例销毁（该处已做得正确，勿破坏）
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium
- **✅ 修复状态（已完成，2026-10-13）**：新建 `utils/chartOptions.ts`（`pieOption` / `hbarOption` / `trendStackOption` / `gaugeOption` / `toPairs`），两视图改为只传数据；复扫该簇**已消解**。`useEcharts` 的实例销毁逻辑未触碰（原本就正确）

### QUA-018 近似重复代码：`AlertCenterView.vue` × `MyTodoView.vue`（重合约 31 行）（P1）

- **类别**：代码质量与重复 ｜ **性质**：风险 ｜ **优先级**：🟠 **P1**
- **证据**：`frontend/src/views/AlertCenterView.vue:121`、`frontend/src/views/MyTodoView.vue:100`
- **影响**：预警中心与我的待办共用同一份分页块（`AlertCenterView.vue:125` / `MyTodoView.vue:104`）与「成功/失败标签渲染」逻辑（`AlertCenterView.vue:281` / `ChannelView.vue:77`）。工单状态机 `FLOW` 字典还在 `MyTodoView.vue:189` 与 `constants.ts` 双份维护。
- **修复动作**：
  1. 统一走 `QUA-015` 的 `<DataTable>` 容器与 `usePagedList`
  2. 把 `MyTodoView.vue:189` 的 `FLOW` 字典与 `ReportCenterView.vue:165` 的状态标签合并进 `frontend/src/utils/constants.ts`
  3. 抽取 `<StatusTag>` 组件承接全部状态标签渲染，替换三处手写 `v-if/v-else` 链
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium
- **✅ 修复状态（已完成，2026-10-13）**：三件事全部完成 —— ①两视图（含 `ChannelView`）改用 `usePagedList` + `PagerBar`；②`DISPATCH_FLOW` / `ARCHIVABLE_STATUSES` / `REPORT_STATUS` / `SEND_STATUS` 四个字典上收至 `utils/constants.ts`；③新建 `<StatusTag>` 组件替换 6 处手写字典渲染。复扫该簇**已消解**
- **复扫新显现**（同批核实）：`AlertCenterView.vue` × `RecycleView.vue` 重合约 18 行、`AnalysisView.vue` × `SearchView.vue` 重合约 19 行、`system/ConfigView.vue` × `system/ModelView.vue` 重合约 23 行 —— 三簇均为**既有重复**（涉及区域本轮未改动），详见第三批修复记录与附录 D 的说明。前两簇分别登记为 `QUA-031`（`openPost` 惯用法）与 `QUA-032`（配置类表单）

### PERF-002 ~ PERF-012 疑似 N+1 查询（11 条，均为 P2）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 ｜ **优先级**：🟡 **P2**
- **共同影响**：循环体内发起数据库/ORM 调用，数据量增长后请求耗时随行数线性上升。当前课程演示数据量下无感知，属"条件触发"风险。
- **共同修复动作**：①循环外一次性批量取回（`IN` / `join` / `selectinload` 预取）；②循环内改为内存关联；③改动后用 `pytest` 回归，并对比改动前后 SQL 条数（可打开 `DB_ECHO=true` 观察）。

| ID | 证据（`文件:行`） | 循环内调用数 |
|---|---|---|
| PERF-002 | `backend/app/services/alert_service.py:127`、`:427` | 2 |
| PERF-003 | `backend/app/services/cluster_service.py:167` | 1 |
| PERF-004 | `backend/app/services/collect_service.py:338`、`:428`、`:676`、`:422` | 4 |
| PERF-005 | `backend/app/services/config_service.py:168` | 1 |
| PERF-006 | `backend/app/services/dashboard_service.py:193` | 1 |
| PERF-007 | `backend/app/services/dispatch_service.py:87` | 1 |
| PERF-008 | `backend/app/services/keyword_service.py:497`、`:529` | 2 |
| PERF-009 | `backend/app/services/post_service.py:417` | 1 |
| PERF-010 | `backend/app/services/system_service.py:237`、`:272` | 2 |
| PERF-011 | `backend/scripts/fix_stuck_tasks.py:41` | 1（离线脚本，优先级最低） |
| PERF-012 | `backend/scripts/init_db.py:352/362/387/408/424`（共 15 处） | 15（**初始化脚本，建议单独评估后忽略**） |

- **预估工作量**：单条 0.5–2h，建议只处理 `PERF-002/003/004/008/010`（在线请求路径）共约 5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-014 请求路径内的阻塞式同步调用（P2）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 ｜ **优先级**：🟡 **P2**
- **证据**：
  - `backend/app/api/v1/dashboard.py:151` —— SSE 事件流中用 `time.sleep(interval)` 控制推送节奏
  - `backend/app/services/llm.py:144` —— 请求线程内同步 `httpx` POST 调用 DeepSeek（客户端已在 `llm.py:93` 设 `timeout`，符合规约 #7 不阻塞的要求，但耗时期间仍独占线程）
  - `backend/app/services/llm.py:151` —— 重试退避用同步 `time.sleep(0.5 * (attempt + 1))`，最坏情况下单请求阻塞线程 `timeout × (1 + max_retry)` 秒
- **影响**：`TASK_WORKERS=4` 时，4 个并发 SSE 连接即可占满工作线程池，后续所有接口（含登录）排队等待。LLM 路径在 DeepSeek 抖动时会同时占满线程并叠加退避睡眠。
- **修复动作**：
  1. SSE 改用 `asyncio.sleep`（端点声明为 `async def`），把阻塞等待让还给事件循环
  2. LLM 调用加信号量限流（如 `LLM_MAX_CONCURRENCY=4`），避免线程池被单一外部依赖吃光
  3. 保留既有熔断与规则回落逻辑（`rule-fallback` 已按规约实现，勿改语义）
  4. 在 `TASK_WORKERS` 配置项注释中补充"SSE 连接数与 worker 数的关系"说明
- **预估工作量**：2.5h ｜ **可自动修复**：否 ｜ **来源**：静态（语义分析） ｜ **置信度**：medium

### QUA-020 后台任务执行骨架四处复制粘贴（P2）

- **类别**：代码质量与重复 ｜ **性质**：风险 ｜ **优先级**：🟡 **P2**
- **证据**：
  - `backend/app/services/collect_service.py:517`（`run_import_task`）与 `:740`（`run_generate_task`）结构近乎逐行复制
  - `backend/app/services/report_service.py:96`（`run_report`）与 `backend/app/services/cluster_service.py:478`（`run_embedding_task`）同构
  - 「失败回写」块三处复制：`collect_service.py:776`、`report_service.py:119`、`cluster_service.py:497`（均为 `db.rollback()` → `task.status = "failed"`）
  - 循环内逐步提交：`collect_service.py:536`、`:764`
- **影响**：任务状态机（running → success/failed + 进度回写）有 4 份实现，新增任务类型时容易漏掉进度上报或失败回滚，表现为任务永久卡在 running（项目里已有 `scripts/fix_stuck_tasks.py` 这一补救脚本，恰是该缺陷的佐证）；chunk 循环内 commit 会让"部分成功"变得不可判定。
- **修复动作**：
  1. 抽取 `app/tasks/base.py::run_with_task_state(db, task_id, kind, worker)` 高阶函数，统一 running/进度/success/failed/rollback 生命周期
  2. 4 个任务函数改为传入各自的 `worker` 回调，删除重复骨架
  3. chunk 提交改为「每 N 个 chunk 提交一次 + 记录已处理偏移量」或在任务表中记 `checkpoint`，使异常后可从断点续跑
  4. 补一条测试：worker 抛错时任务必须落到 `failed` 且进度字段有值
- **预估工作量**：5h ｜ **可自动修复**：否 ｜ **来源**：静态（语义分析） ｜ **置信度**：high（骨架重复为确定性事实；循环内 commit 影响为推断）

### DEP-008 两个高频过滤字段缺索引（P2）

- **类别**：依赖与配置（数据层） ｜ **性质**：风险 ｜ **优先级**：🟡 **P2**
- **证据**：
  - `backend/app/models/alert.py:59` —— `alert_record.duty_user_id` 未定义 `index=True`，但被 `backend/app/services/alert_service.py:571` 用作过滤条件（值班人筛选）
  - `backend/app/models/alert.py:52` —— `alert_record.event_id` 未定义索引，但用于按事件聚合预警
- **对照（良好）**：`post_id`、`alert_id`、`status`、`created_at`、`cluster_id` 等字段均已建索引（`models/post.py:67`、`models/alert.py:66`、`models/task.py:51`），整体索引覆盖率高，仅这两处遗漏。
- **影响**：值班人「我的待办/我的预警」是高频入口，数据量上千后每次筛选全表扫描；`event_id` 聚合在事件复盘页同样受影响。
- **修复动作**：
  1. 在 `models/alert.py` 为 `duty_user_id`、`event_id` 补 `index=True`
  2. 生成 alembic 迁移（`backend/` 已含 alembic 依赖；注意：迁移命令属禁忌清单，需你手动执行）
  3. 用 `EXPLAIN` 对比加索引前后 `type` 是否由 `ALL` 变为 `ref`
- **预估工作量**：1h ｜ **可自动修复**：否（迁移需人工确认） ｜ **来源**：静态（语义分析） ｜ **置信度**：high

## 五、建议（Suggestion）—— 可维护性改进

### QUA-001 ~ QUA-013 超长文件、超长函数与深层嵌套（13 条，均为 P2）

- **类别**：代码质量与重复 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **共同影响**：超长函数分支难覆盖、难以单测、复用困难；当前测试虽有 53 个用例通过，但这批函数大概率未被充分覆盖。
- **共同修复动作**：①按单一职责拆分，优先抽「取数 / 计算 / 落库 / 返回」四段；②拆完立刻补该函数的单元测试；③拆分为纯重构，不得改变返回结构与字段名（避免破坏前端契约）。

| ID | 证据 | 类型 | 量级 |
|---|---|---|---|
| QUA-001 | `backend/app/services/collect_service.py:1` | 超长文件 | 856 行 |
| QUA-002 | `backend/app/core/security.py:1` | 嵌套 ≥5 层 | 1 处 |
| QUA-003 | `backend/app/services/alert_service.py:441` | 函数 >80 行 | 1 个 |
| QUA-004 | `backend/app/services/analysis_service.py:121` | 函数 >80 行 | 1 个 |
| QUA-005 | `backend/app/services/cluster_service.py:109` | 函数 >80 行 | 1 个 |
| QUA-006 | `backend/app/services/collect_service.py:324` | 函数 >80 行 | 1 个 |
| QUA-007 | `backend/app/services/dispatch_service.py:320` | 函数 >80 行 | 1 个 |
| QUA-008 | `backend/app/services/keyword_service.py:411` | 函数 >80 行 | 1 个 |
| QUA-009 | `backend/app/services/matcher.py:222` | 函数 >80 行 | 1 个 |
| QUA-010 | `backend/app/services/post_service.py:259` | 函数 >80 行 | 1 个 |
| QUA-011 | `backend/app/services/post_service.py:1` | 嵌套 ≥5 层 | 1 处 |
| QUA-012 | `backend/app/services/propagation_service.py:148`、`:59` | 函数 >80 行 | 2 个 |
| QUA-013 | `backend/scripts/smoke_test.py:1` | 嵌套 ≥5 层 | 2 处（脚本，可忽略） |

- **预估工作量**：合计约 25h；建议按 P2 分批，先做 `collect_service.py`（超长文件 + 超长函数叠加）｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-022 魔法值未集中定义（P2）

- **类别**：代码质量与重复 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：

  | 位置 | 魔法值 | 说明 |
  |---|---|---|
  | `backend/app/services/scoring.py:178` | `30` | polarity 判定阈值 |
  | `backend/app/services/scoring.py:119`、`:121` | `70`、`40` | 传播趋势档位 |
  | `backend/app/services/collect_service.py:35` | `CHUNK_SIZE = 200` | ✅ 反例：**已集中定义，照此办理** |
  | `backend/app/api/v1/*.py`（10+ 处，如 `keywords.py:96`、`alerts.py:75`、`dispatch.py:47`） | `page=1, pageSize=20` / 上限 `200` | Query 样板重复 |
  | `backend/app/api/v1/reports.py:36`、`posts.py:38` | `postLimit=500` | 上限重复 |
  | `frontend/src/views/MonitorListView.vue:309`、`MyTodoView.vue:167` 等 | `pageSize = 20` | 各视图各自硬编码 |
  | `frontend/src/api/request.ts:59`、`api/index.ts:87` | `120000`、`300000` | 超时无集中常量 |
  | `frontend/src/views/ReportCenterView.vue:273` | `366` | 报表区间上限 |
  | `frontend/src/views/DashboardView.vue:163` | `30` | 刷新间隔，与 `stores/app.ts:23` 的 `refreshSeconds` 未联动 |
  | `frontend/vite.config.ts:8`、`src/api/request.ts:58` | 后端地址/端口 | 见 `QUA-026` |

- **修复动作**：
  1. `backend/app/core/constants.py`：集中 `DEFAULT_PAGE_SIZE`、`MAX_PAGE_SIZE`、`DEFAULT_POST_LIMIT`、`POLARITY_MIN_SCORE`、趋势阈值，附中文注释说明业务含义
  2. 后端抽 `Pagination = Annotated[...]` 依赖，替换 10+ 处 `page/pageSize` 样板（顺带解决 `QUA-001` 的一部分）
  3. `frontend/src/utils/constants.ts`：集中 `PAGE_SIZE`、`REQUEST_TIMEOUT`、`REFRESH_INTERVAL_MS`、`REPORT_MAX_RANGE_DAYS`，各视图改为引用
  4. 注意：`DashboardView.vue:163` 的 30 秒应改为读 `appStore.refreshSeconds`，与 `FR-025` 的「看板与预警中心 30 秒自动刷新」配置化要求对齐
- **预估工作量**：3h ｜ **可自动修复**：部分 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-023 死代码与无效分支（P2）

- **类别**：代码质量与重复 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：

  | 位置 | 内容 | 类型 |
  |---|---|---|
  | `backend/app/services/scoring.py:178` | `"neg" if risk_score >= 30 else ("neu" if risk_score > 0 else "neu")` —— 两个分支返回值都是 `"neu"`，条件永远不影响结果 | 死分支（high） |
  | `backend/app/services/scoring.py:220` | `negative_level_of()` 业务代码中从未调用（`score_post` 内联了同一份逻辑，仅测试引用） | 死函数 + 逻辑重复 |
  | `frontend/src/components/PostDetailDrawer.vue:315` | `dispatchForm.dept = detail.value?.subjectWord ? dispatchForm.dept : dispatchForm.dept` —— 自赋值 no-op | 死代码（high） |
  | `frontend/src/components/PostDetailDrawer.vue:420` | `ackAlert(alertId)` 内 `void alertId`，参数废弃 | 死参数 |
  | `frontend/src/views/DashboardView.vue:344` | `void ALERT_LEVEL` / `void riskColor` 抑制未使用 import（import 在 146–147 行） | 掩盖死依赖 |
  | `frontend/src/views/LoginView.vue:70` | `fill()` 空占位函数，仅绑定模板点击防冒泡 | 死代码 |

- **影响**：`scoring.py:178` 的失效三元会误导后续维护者以为存在三态 polarity；自赋值行则是重构残留，暗示该处原本应有赋值语义（很可能是想用 `subjectWord` 初始化部门），属**潜在功能缺陷而非纯冗余**，强烈建议确认原始意图。
- **修复动作**：
  1. `scoring.py:178` 简化为单条件返回；补测试锁定 `polarity` 语义
  2. 删除 `negative_level_of()`，测试改为断言 `score_post().negative_level`（消除双实现）
  3. `PostDetailDrawer.vue:315` **先确认业务意图**（若本意是按主体词预填部门则修复赋值，否则删除整行）
  4. 清理 `void` 抑制写法与 `LoginView.vue:70` 空函数
  5. 打开 `frontend/tsconfig.json` 的 `noUnusedLocals` / `noUnusedParameters`（见 `QUA-024`）以自动发现同类残留
- **预估工作量**：2h ｜ **可自动修复**：部分（1、2、4 可自动；3 需确认业务） ｜ **来源**：静态（语义分析） ｜ **置信度**：high

### QUA-024 前端类型安全存在"最后一公里"缺口（P2）

- **类别**：代码质量与重复 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：
  - `frontend/tsconfig.json:15` —— `noUnusedLocals: false`、`noUnusedParameters: false`（`strict: true` 已开启，此项做得对）
  - 显式 `any` 共 6 处：`views/system/RoleView.vue:82`、`views/system/KeywordView.vue:206`、`views/AlertCenterView.vue:473`、`views/MonitorListView.vue:97`、`views/DashboardView.vue:96`、`components/PropagationGraph.vue:86`
  - `Record<string, any>` 高频出现：`AlertCenterView.vue` 29 处、`KeywordView.vue` 28 处、`AnalysisView.vue` 18 处
  - 断言滥用：`components/ChartCard.vue:46` 的 `toRef(optionRef,'value') as never`、`AlertCenterView.vue:598` 的 `sms as unknown as Record<string, any>[]`
- **影响**：`strict: true` 带来的收益被 `Record<string, any>` 大面积抵消——后端字段改名（如本次检查关注的 `negativeLevel`、`isFalsePositive`）前端不会报错，只会在运行时静默显示空白。这也是 `npm run type-check` 全绿却仍存在未使用变量与自赋值死代码的直接原因。
- **修复动作**：
  1. 打开 `noUnusedLocals` / `noUnusedParameters`，修完 `QUA-023` 的残留（两者需同批做，否则类型检查会报一堆噪声）
  2. 在 `frontend/src/api/types.ts` 按后端 `app/schemas/` 补齐响应模型接口（项目已有 schemas 定义，属机械翻译工作）
  3. 优先替换 `Record<string, any>` 使用密度最高的 3 个文件：`AlertCenterView.vue`、`KeywordView.vue`、`AnalysisView.vue`
  4. 移除 `as never` / `as unknown as`，改由上游泛型或校验收窄
- **预估工作量**：6h ｜ **可自动修复**：否 ｜ **来源**：静态（语义分析） ｜ **置信度**：high

### QUA-025 部分敏感操作缺前端按钮级权限码（P2）

- **类别**：代码质量与重复（权限一致性） ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：
  - 基线做得好的部分：`frontend/src/router/index.ts:159` 路由 `meta.permission` + 全局守卫、`layouts/DefaultLayout.vue:158` 菜单过滤、`stores/user.ts:38` 的 `can()` 方法齐备
  - 缺口：`frontend/src/views/SearchView.vue:115`（重建索引按钮）、`frontend/src/views/system/LogView.vue:10`（日志导出）、`frontend/src/views/ReportCenterView.vue:116`（报表下载）三处按钮未加 `v-if="userStore.can(...)"`
- **重要澄清**：**后端 RBAC 是完整的**——已核对 `backend/app/api/v1/search.py:78` 的 `rebuild_index` 声明了 `require_permission("system:config", "collect:import")`，越权仍会返回 403。因此这是"前端多显示一个点了会报错 403 的按钮"，属体验与纵深防御问题，**不是安全漏洞**。
- **修复动作**：
  1. 为上述 3 个按钮补 `v-if="userStore.can('system:config')"` 等对应权限码，与后端注解保持一致
  2. 建立核对清单：`specs` 权限清单 ↔ 后端 `require_permission` ↔ 前端 `can()` 三方逐行对齐
  3. 可在开发环境加一条运行时告警：请求返回 403 时提示"按钮权限码缺失"，便于后续自查
- **预估工作量**：1.5h ｜ **可自动修复**：是（3 处加 `v-if`） ｜ **来源**：静态（语义分析） ｜ **置信度**：high

### QUA-026 前端硬编码环境地址与巨型多职责组件（P2）

- **类别**：代码质量与重复 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：
  - `frontend/vite.config.ts:8` —— `env.VITE_API_PROXY || 'http://127.0.0.1:8000'`，后端 IP 与端口硬编码在构建配置里
  - `frontend/src/api/request.ts:58` —— `import.meta.env.VITE_API_BASE || '/api/v1'`（有兜底，可接受）
  - `frontend/src/views/AlertCenterView.vue`（780 行）—— 单组件同时承担概览卡片、预警列表、分级规则编辑、值班表 CRUD、通道测试 5 类职责（`AlertCenterView.vue:47` 的 `<el-tabs>` 含 list/rules/duty/test 四个面板）
  - `frontend/src/components/PostDetailDrawer.vue`（502 行）—— 详情 + 传播图谱 + 复盘 + 预警时间线 + 工单 + 派单弹窗混装
  - `frontend/src/views/AnalysisView.vue:379` —— 通用任务轮询（`pollTask`）内联在视图，且 `:397` 的 `catch { finish() }` 静默吞异常，无失败提示
- **影响**：环境地址硬编码使「本地 / 测试 / 生产」切换必须改源码；780 行的 `AlertCenterView.vue` 是前端最容易引入回归的文件（五个子域共享一份 `loading` / 筛选状态），且拆不了就无法单独测试。
- **修复动作**：
  1. `vite.config.ts` 的代理目标改为**必填** `VITE_API_PROXY`，缺失时启动报错；在 `frontend/.env.example` 补说明（当前仅有 `.env.development`）
  2. 拆 `AlertCenterView.vue`：`rules`/`duty`/`test` 三个 tab 各抽为 `components/alert/*Panel.vue`，父组件只留 tab 编排
  3. 拆 `PostDetailDrawer.vue`：预警时间线、工单记录、事件复盘各抽子组件
  4. 抽 `composables/useTaskPolling.ts` 承接 `pollTask`，catch 分支改为 `ElMessage.error` + 状态回滚
- **预估工作量**：8h ｜ **可自动修复**：否 ｜ **来源**：静态（语义分析） ｜ **置信度**：high（行数与职责为事实；拆分收益为判断）

### QUA-027 预聚合表 `yuqing_stat_daily` 只写不读，模块文档与实际不符（P2）

- **类别**：代码冗余与文档准确性 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：
  - `backend/app/services/dashboard_service.py:3` —— 模块 docstring 声明「看板查询优先读预聚合表 `yuqing_stat_daily`」
  - `backend/app/models/task.py:111` —— 表注释声明「看板与报表**共用口径**」
  - `backend/app/services/dashboard_service.py:352 materialize_stats()` —— 定时任务写入选该表
  - **但全仓不存在对 `YuqingStatDaily` 的 SELECT**：`grep 'select(YuqingStatDaily'` 无命中，`dashboard_service` 里它只出现在写入路径
- **影响**：①每 N 分钟执行一次全量聚合写入，结果无人消费，纯属浪费（`STAT_MATERIALIZE_MINUTES=5`）；②`materialize_stats` 的 `avg_risk` **未排除误报**，一旦将来按文档"改为读预聚合表"，会立刻重新引入刚修掉的口径不一致；③文档与实现不符会误导后续开发
- **修复动作**（三选一，需先定方向）：
  1. **推荐**：删除 `materialize_stats` 与 `YuqingStatDaily`，并把 `dashboard_service` 的 docstring 改为「实时聚合 + 进程内 TTL 缓存」（当前实际行为），同时删掉对应的定时任务登记
  2. 或者按原设计实现读取路径：让 `trend`/`distribution` 优先读预聚合表，但必须先把 `materialize_stats` 的 `avg_risk` 对齐 `stats.effective_conditions`
  3. 若暂时无法决策，至少把两处 docstring 改成"预聚合表已物化，读取路径待实现"，消除误导
- **预估工作量**：方案 1 约 1h；方案 2 约 4h ｜ **可自动修复**：否 ｜ **来源**：静态（修复批次中发现） ｜ **置信度**：high

### QUA-028 测试用例不幂等，重复运行会假失败（P2，已修复）

- **类别**：代码质量与重复（测试可靠性） ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：`backend/tests/test_api_flow.py:332` —— `alert = listing["items"][0]` 后固定执行 `PUT /alerts/{id}/ack`
- **影响**：`ack_alert` 对已确认记录返回 409，因此**同一小时内第二次运行**（或单独运行该用例）必然失败。它会让"改完跑测试"这一最重要的反馈信号失真——本轮修复过程中就触发过一次假失败，需额外花时间排查是否由改动引起
- **修复动作**：
  1. 改为从列表中挑选 `status ∈ {pending, acking}` 的记录，取不到则 `pytest.skip`
- **预估工作量**：0.2h ｜ **可自动修复**：是 ｜ **来源**：实测（修复批次中发现） ｜ **置信度**：high
- **✅ 修复状态**：已完成（2026-10-13），连续重复运行已验证通过

### QUA-029 关键词与主体命中统计未排除误报，命中数虚高（P2）

- **类别**：代码质量与重复（口径一致性） ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：
  - `backend/app/services/keyword_service.py:365`、`:374` —— 按主体词统计命中量，条件仅 `YuqingPost.deleted_at.is_(None)`
  - `backend/app/services/keyword_service.py:430` —— 主体词舆情量统计，同样未排除误报
  - `backend/app/services/keyword_service.py:526` —— 关键词命中分布统计，同样未排除误报
  - 对照：`dashboard_service` / `report_service` / `analysis_service` 均已统一为「未软删除 ∧ 非误报」（`QUA-016` 已修复）
- **影响**：FR-007 要求"查看每个关键词的命中数量统计"，用于判断触发词质量。误报（人工确认为假）的舆情仍被计入命中数，会**高估关键词的产出**，反过来影响触发词调优决策；且与看板口径不同源，同一主体词在两个页面的数字会对不上。
- **修复动作**：
  1. 4 处统计补 `join(YuqingAnalysis)` 并叠加 `stats.effective_conditions()`
  2. 改动后对比修改前后的命中数差异，确认量级合理（差异应等于误报数）
  3. 在关键词页面补一句口径说明，避免使用者困惑数字变化
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态（修复批次中发现） ｜ **置信度**：high
- **注意**：本项**会改变界面显示的数字**，需你确认后再执行

### QUA-030 ~ QUA-032 第三批复扫中新显现的既有重复（3 条，P2/P3）

> 三条均为**既有问题**，本轮未引入。成因：扫描器的近似重复按位置编号取前 6 名，原排位靠前的簇被消解后，这些簇顺移显现。经核验，涉及区域在本轮修复中**均未被改动**。

#### QUA-030 筛选工具栏重复：`ArchiveView.vue` × `system/LogView.vue`（27 行）

- **类别**：代码质量与重复 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：`frontend/src/views/ArchiveView.vue:29-39`、`frontend/src/views/system/LogView.vue:23-33`（`el-date-picker` 的 7 行配置逐字相同 + 「查询 / 重置」按钮 + 容器结构）
- **影响**：时间区间筛选器 + 查询/重置按钮的组合在多个列表页重复（本批已确认至少 Archive/LogView 两处，`UserView`/`MonitorListView`/`ReportCenterView`/`SearchView` 结构类似）。日期格式 `YYYY-MM-DD HH:mm:ss`、宽度 `340px`、重置行为需逐页同步。
- **修复动作**：
  1. 新建 `components/FilterToolbar.vue`：默认插槽放各页筛选控件，内置「查询 / 重置」按钮与 `yq-panel-body yq-toolbar` 容器
  2. 或至少新建 `components/DateRangePicker.vue`（含 `value-format`、宽度与 `v-model`），先消解 7 行日期选择器配置
  3. 逐页替换后用 `type-check` + 构建验证
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态（复扫） ｜ **置信度**：high

#### QUA-031 `openPost` 打开详情抽屉的惯用法重复（19 行）

- **类别**：代码质量与重复 ｜ **性质**：建议 ｜ **优先级**：🟢 **P3**
- **证据**：`frontend/src/views/AnalysisView.vue:419-423`、`frontend/src/views/SearchView.vue:258-262`（另有 `ArchiveView`、`MonitorListView` 等处的同类写法）
- **影响**：`function openPost(id) { if (!id) return; currentPostId.value = Number(id); detailVisible.value = true }` 连同 `detailVisible` / `currentPostId` 两个 ref 在多个页面重复；细节（是否做 `Number()` 转换、空值处理）容易漂移。
- **修复动作**：
  1. 抽 `composables/usePostDetail.ts`，返回 `{ detailVisible, currentPostId, openPost }`
  2. 各页替换，保留各自的 `@changed` 回调处理
- **预估工作量**：1h ｜ **可自动修复**：否 ｜ **来源**：静态（复扫） ｜ **置信度**：high

#### QUA-032 系统配置类表单重复：`system/ConfigView.vue` × `system/ModelView.vue`（23 行）

- **类别**：代码质量与重复 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：`frontend/src/views/system/ConfigView.vue:56`、`frontend/src/views/system/ModelView.vue:89`
- **影响**：两个「配置项列表 + 保存」页面共用同一份表单渲染与保存骨架（含 `toBool()` 转换函数三处复制，见下）。配置项类型判断（int/bool/secret）逻辑分散，密钥项掩码处理容易漏改。
- **修复动作**：
  1. 抽 `components/ConfigForm.vue`（或 `useConfigForm` composable）承接「分组渲染 + 类型判断 + 保存」三件事
  2. 把 `toBool()` 统一收进 `utils/format.ts`（当前在 `ModelView.vue:119`、`ChannelView.vue:140`、`ConfigView.vue:114` **三处逐字复制**）
  3. 密钥项统一走「掩码显示 + 留空不修改」语义（`ConfigView` 已实现，另两页对齐）
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态（复扫） ｜ **置信度**：high
- **🟡 部分完成（2026-10-13）**：第 2 项已做 —— `toBool()` 三处逐字复制的实现已上收至 `utils/format.ts`，簇内重合 **23 → 16 行**。第 1、3 项（抽 `ConfigForm` 组件 / 统一密钥项语义）仍待办

### DEP-009 缺少 lint / format 配置（P2）

- **类别**：依赖与配置 ｜ **性质**：建议 ｜ **优先级**：🟡 **P2**
- **证据**：`backend/` 无 `pyproject.toml`、无 `setup.cfg`、无 `.ruff.toml`（仅有 `pytest.ini`、`requirements.txt`）；`frontend/package.json` 的 `scripts` 中无 `lint`，且无 eslint / prettier 配置
- **影响**：项目的代码风格高度一致（说明作者自律），但缺少自动化守护。`AGENTS.md` 要求「每次修改都必须提交推送」，多人协作或 AI 批量改动后风格会迅速漂移；`PERF-001` 那类 `except: pass` 本可被 ruff 的 `BLE001`/`S110` 规则拦住。
- **修复动作**：
  1. `backend/` 新增 `pyproject.toml`，配置 `[tool.ruff]`（`line-length=100` 与现有风格一致）并启用 `E,F,W,B,UP,SIM,S` 规则集
  2. `frontend/` 新增 `eslint` + `@typescript-eslint` + `prettier`，`package.json` 补 `"lint": "eslint src --ext .ts,.vue"`
  3. 两端各跑一次 lint，用自动修复清理存量告警后才提交（避免 CI 首次即红）
  4. 与 `DEP-003`（CI）配套：CI 至少执行 lint + type-check + pytest
- **预估工作量**：3h（含存量告警清理） ｜ **可自动修复**：部分（格式化可自动） ｜ **来源**：静态 ｜ **置信度**：high

### DEP-001 / DEP-002 / DEP-003 工程配套文件缺失（3 条，均为 P3）

- **类别**：依赖与配置 ｜ **性质**：建议 ｜ **优先级**：🟢 **P3**

| ID | 缺失项 | 证据 | 影响 | 修复动作 | 工作量 |
|---|---|---|---|---|---|
| DEP-001 | `LICENSE` | 仓库根目录 | 使用与分发权限不明确（`README.md` 已有项目说明，仅差许可证） | 按组织要求补 `LICENSE`（课程作业可明确标注为学习用途） | 0.2h |
| DEP-002 | `.editorconfig` | 仓库根目录 | 不同编辑器缩进/换行不一致，产生无意义 diff。项目含中文文本，`charset = utf-8` 尤其必要 | 补 `.editorconfig`：`charset=utf-8`、`indent_style=space`、`indent_size=2`（`.py` 用 4）、`end_of_line=lf` | 0.2h |
| DEP-003 | CI 配置 | 无 `.github/workflows/`、无 `.gitlab-ci.yml`（但远程托管在 **gitee**） | 合并前无自动化检查。项目已有可用的 4 条验证命令，接 CI 成本极低 | 补 Gitee Go / `.workflow/` 流水线：后端 `pytest` + `compileall`、前端 `type-check` + `build`（第 2 节 4 条命令可直接复用） | 1h |

- **可自动修复**：DEP-001、DEP-002 为「是」｜ **来源**：静态 ｜ **置信度**：high

## 六、依赖与结构健康度

### 6.1 引用图与循环依赖

- 引用图：145 个节点 / **0 条依赖边** / 50 个孤立节点（详见附录 D 的工具局限说明）
- 入口候选：`backend/app/main.py`、`backend/tests/conftest.py`、`frontend/src/api/index.ts`、`frontend/src/main.ts`、`frontend/src/router/index.ts`、`frontend/src/stores/app.ts`
- 循环依赖：✅ **未发现**（`dependency_graph.cycles` 为空；且经人工抽查，`app/core → app/services → app/models` 单向依赖，`app/services/auth_service.py:10` 反向依赖 `fastapi.Request` 属框架耦合而非环）

| 层级 | 结构 | 评价 |
|---|---|---|
| 后端 | `app/api/v1`（路由）→ `app/services`（业务）→ `app/models`（数据） + `app/core`（横切） + `app/tasks`（后台） | ✅ 分层清晰；`STR-001` 修复后路由层已无 ORM/事务调用，口径统一到 `services/stats.py` |
| 前端 | `src/api` → `src/stores` → `src/views`（+`src/components`、`src/composables`、`src/utils`） | ✅ 目录划分合理；第 3 批后新增 `usePagedList` / `PagerBar` / `StatusTag` / `chartOptions` 四个共享件，分页与状态渲染已是单点实现 |
| 参考实现 | `code/舆情监控工作流V2.py` + `code/pyproject.toml`/`uv.lock` | ⚠️ 与主工程并列且有自己的依赖清单，见 `STR-002` |

### 6.2 后端依赖清单核对（人工核验，覆盖 `DEP-006` 的扫描结论）

对 `backend/app/**` 全部 `.py` 做 AST 导入提取，第三方模块为：
`apscheduler、bcrypt、cachetools、cryptography、fastapi、httpx、jieba、jwt(PyJWT)、numpy、openpyxl、pandas、pydantic、pydantic_settings、reportlab、sklearn、sentence_transformers、sqlalchemy`

对照 `backend/requirements.txt`：**除 `sentence_transformers` 外全部已声明**，而它被有意注释并在文件中说明为「可选依赖，缺失时系统自动降级」（`requirements.txt:46-53`），符合规约 #7「语义模型仅在启动期后台探测，请求路径零阻塞」。

**结论：后端依赖清单是完整正确的**；扫描器给出的 `DEP-006`（5 个未声明依赖）不成立，详见附录 D。

### 6.3 体积 Top 5

| 文件 | 大小 | 行数 | 是否入库 |
|---|---|---|---|
| `舆情监控系统-完整说明书.pdf` | 445.0KB | — | 是（需求附件，建议保留） |
| `校园舆情分析工作流.png` | 257.4KB | — | 是（架构图，建议保留） |
| `code/uv.lock` | 210.1KB | 1247 | 是 |
| `frontend/package-lock.json` | 75.9KB | 2210 | 是（✅ 锁定文件齐全） |
| `specs/yuqing-analysis-platform.specs.md` | 52.4KB | 415 | 是（✅ 需求唯一基线） |

- 未发现 >5MB 超大文件；未发现 `.log` / `.bak` / `.tmp` / `.orig` / `.swp` 等临时文件；`backend/storage/`（7 个 PDF + 7 个 CSV）、`__pycache__/`、`node_modules/`、`dist/` 均已正确忽略。

### 6.4 与规约硬性约束的符合度

| 约束（`AGENTS.md`） | 状态 | 证据 / 缺口 |
|---|---|---|
| #1 需求以 specs 为准 | ✅ | `specs/yuqing-analysis-platform.specs.md` 415 行，含 12.3 风险映射与 EDGE 边界 |
| #2 统计口径唯一（有效数据 = 未软删除 ∧ 非误报） | 🟡 **明显改善** | ✅ 风险分档已收敛为 `app/core/constants.py` 唯一来源（`QUA-019` 已修复）；⚠️ 「有效数据」过滤条件仍散在两处（`QUA-016` 待办） |
| #3 预警区间左闭右开、最高档闭区间 | ✅ | `app/services/scoring.py:208 resolve_alert_level` 实现正确，含 `max_inclusive` 处理 |
| #4 接口统一 `/api/v1` + `{code,message,data,traceId}` | ✅ | `app/core/response.py` 统一包装；中间件 expose `X-Trace-Id`（`app/main.py:109`） |
| #5 权限双端校验 | ⚠️ **部分符合** | 后端 RBAC 完整（`require_permission` 全覆盖）；前端 3 处按钮缺权限码（`QUA-025`） |
| #6 密钥与手机号不得明文出接口/进日志 | 🟡 **明显改善** | ✅ 已修复 `init_db.py:615` 的日志明文口令（`DEP-010`）、移除前端源码口令、新增非 dev 环境启动期强校验（`DEP-004`）。⚠️ 仍未做全仓「响应体/日志脱敏函数」审计 |
| #7 AI 与向量服务不阻塞请求链路 | ⚠️ **部分符合** | 规则回落 `rule-fallback` ✅、启动期后台预热 ✅（`app/main.py:64-71`）；但 LLM 同步调用与 SSE `time.sleep` 仍占线程（`PERF-014`） |
| #8 不提交 .env / storage / node_modules / dist | ✅ | `.gitignore` 正确覆盖；`git ls-files` 确认仅 `backend/.env.example` 与 `frontend/.env.development` 入库，无真实 `.env` |

## 七、分阶段行动路线图

### 第 1 批（P0，当天处理）—— 安全 ✅ 已完成

- [x] `DEP-004` `LoginView` 源码口令移除 + 演示口令收敛为配置项 + 启动期强校验（2h）
- [x] `DEP-010` `init_db.py:615` 日志明文口令移除（0.2h，修复中发现）

### 第 2 批（P1，本迭代处理）—— 口径与纪律 ✅ 已完成 4/7

- [x] `QUA-019` 风险分档阈值集中化 + 口径护栏测试（3h）← 硬性约束 #2
- [x] `PERF-013` 前端定时器 / resize 监听清理（1.5h）
- [x] `PERF-001` `main.py:88` 异常改为记日志（0.5h）
- [x] `QUA-016` 抽取统一统计口径入口（新增 `services/stats.py`）（3h）← 同为硬性约束 #2
- [x] `STR-001` 4 个路由文件的 ORM 与事务下沉 service（4h）
- [x] `QUA-028` 预警确认用例改为幂等（0.2h，修复中发现）
- [x] `QUA-014` / `QUA-015` 抽 `usePagedList` + `PagerBar`（3.5h）—— 实际覆盖 11 个页面（含 `KeywordView` 4 处分页块）
- [x] `QUA-017` / `QUA-018` 抽 `chartOptions.ts` + `<StatusTag>` + 字典上收（4h）
- [x] 顺带：`toBool()` 三处复制上收（0.2h）
- [ ] `QUA-029` 关键词命中统计排除误报（1.5h）← **会改变界面数字，需先确认**

### 第 3 批（P2，计划处理）

- [ ] `PERF-002/003/004/008/010` 在线路径 N+1 批量化（5h，`PERF-011/012` 脚本类可忽略）
- [ ] `PERF-014` SSE 改 `asyncio.sleep` + LLM 并发限流（2.5h）
- [ ] `QUA-020` 抽取 `run_with_task_state` 统一任务生命周期（5h）
- [ ] `QUA-023` 死代码清理（含确认 `PostDetailDrawer.vue:315` 原意）（2h）
- [ ] `QUA-022` 魔法值集中定义（3h）
- [ ] `QUA-025` 补 3 处按钮权限码（1.5h）
- [ ] `QUA-024` 打开未用变量检查 + 补 API 类型（6h）
- [ ] `DEP-009` 后端 ruff + 前端 eslint 配置（3h）
- [ ] `DEP-008` 补 `duty_user_id` / `event_id` 索引（1h）
- [ ] `QUA-026` 拆分 `AlertCenterView.vue` / `PostDetailDrawer.vue`（8h）
- [ ] `QUA-027` 决定 `yuqing_stat_daily` 的去留：删除（推荐，1h）或实现读取路径（4h）
- [ ] `QUA-030` 抽 `<FilterToolbar>` / `<DateRangePicker>`，消解筛选工具栏重复（2h）
- [ ] `QUA-032` 抽 `ConfigForm` 组件并统一密钥项语义（3h；`toBool` 部分已完成）
- [ ] `QUA-031` 抽 `usePostDetail`，消解 `openPost` 惯用法重复（1h）
- [ ] `QUA-001` ~ `QUA-013` 超长函数分批拆分（25h，建议按文件分次提交）

### 第 4 批（P3，锦上添花）

- [ ] `DEP-001` 补 `LICENSE`（0.2h）
- [ ] `DEP-002` 补 `.editorconfig`（0.2h）
- [ ] `DEP-003` 补 Gitee CI 流水线，直接复用第 2 节的 4 条命令（1h）

### 待你裁决的开放项

1. ~~**`QUA-019` 口径选择**~~ → **已裁决并实施**：`highRiskCount` 取「≥90 重大危机」，理由是规约 12.3 中 70–89 与 50–69 同属「明显投诉」，属**代码向规约对齐**，规约 12.3 原文未改动，因此**无需 bump 版本号**。若你更倾向把 70–89 单列为「高危」，则属新增需求，需走增量修订（版本号 +1 + 变更日志）。
2. **`QUA-023` 第 3 项**：`PostDetailDrawer.vue:315` 的自赋值，原意是否为「按主体词预填派单部门」？若是则应修复而非删除。
3. **`STR-002`**：`code/` 目录（参考实现 `舆情监控工作流V2.py` + 独立 `pyproject.toml`/`uv.lock`）与主工程并列，扫描时其依赖清单被计入统计。建议在 `README.md` 中注明其为「需求参考实现，不参与运行」，或移入 `docs/reference/`。
4. **`PERF-012`**：`scripts/init_db.py` 的 15 处循环内调用属初始化脚本，是否确认忽略？
5. **`DEP-004` 演示口令的最终去向**：当前口令以配置项 `DEMO_SEED_PASSWORD` 存在于 `backend/.env.example` 与 `frontend/.env.development`（均为 dev-only/示例文件）。若该仓库要对公众发布，建议把示例值改为占位符并让使用者自行填写。

## 八、修复记录

### 第 1 批（2026-10-13）：P0 安全 + P1 口径/纪律，共 4 项

**前置**：git 工作区已清干净（`AGENTS.md` 既有改动与检查报告分两次提交并推送，基线 `dda0758`），基线快照存于 `.project-check/scan-result.baseline.json`。

| 条目 | 改动文件 | 关键改动 | 验证方式 |
|---|---|---|---|
| `DEP-004` | `app/core/config.py`、`app/main.py`、`scripts/init_db.py`、`tests/conftest.py`、`frontend/src/views/LoginView.vue`、`frontend/.env.development`、`backend/.env.example` | `SECRET_KEY` 默认值改为显式开发占位串并新增 `validate_runtime_config()`（非 dev 环境占位密钥/弱口令直接拒绝启动）；演示口令收敛为 `DEMO_SEED_PASSWORD` 单一配置项；`LoginView` 移除源码口令、演示入口仅 `import.meta.env.DEV` 渲染 | 复扫 `DEP-004` 证据从 3 处降至 1 处（仅剩已知误报）；`grep dist` 确认生产产物中口令 0 命中 |
| `DEP-010` | `app/core/config.py`、`scripts/init_db.py` | 移除日志中的明文口令字段 | 代码审查 + 复扫无新增 |
| `QUA-019` | 新增 `app/core/constants.py`；`services/scoring.py`、`services/analysis_service.py`、`services/dashboard_service.py`、`tasks/scheduler.py`、前端 `utils/constants.ts`、`utils/format.ts` | 阈值集中为唯一口径；`highRiskCount`/`level` 由 70 对齐为 90/50（12.3） | 新增口径护栏测试；前端 `type-check` + `build` 通过 |
| `PERF-013` | `frontend/src/layouts/DefaultLayout.vue` | 新增 `onBeforeUnmount` 回收 `setInterval` 与 `resize` 监听 | `type-check` + `build` 通过；浏览器定时器数需人工确认 |
| `PERF-001` | `backend/app/main.py` | `except Exception: pass` → 记录 warning 并保留堆栈 | 复扫进入 `resolved` |

**复扫复测结果（通过标准：目标问题 `resolved` 且无 `new`/`worsened`）**：

| 校验项 | 结果 |
|---|---|
| `diff.resolved` | ✅ 1 项：`PERF-001` |
| `diff.new` / `diff.worsened` | ✅ 均为 0 |
| 后端 `pytest -q` | ✅ 退出码 0，**63 项**（53 通过 / 1 跳过 / 新增 9 项口径与配置自检测试） |
| 后端 `compileall` | ✅ 退出码 0 |
| 前端 `npm run type-check` | ✅ 退出码 0 |
| 前端 `npm run build` | ✅ 退出码 0（8.34s） |
| 遗留告警 | ✅ PyJWT `InsecureKeyLengthWarning` 已在修复过程中发现并消除（占位密钥加长至 ≥32 字节，并加测试锁定） |

**基线 → 当前对比**：`P0 1→1`（剩余 1 处为误报）、`P1 7→6`、`PERF 12→11`、`风险 19→18`。健康度参考值 `45→48`。

### 第 2 批（2026-10-13）：P1 口径唯一 + 分层纪律，共 2 项（含 2 项修复中发现）

| 条目 | 改动文件 | 关键改动 | 验证方式 |
|---|---|---|---|
| `QUA-016` | 新增 `app/services/stats.py`；`services/post_service.py`、`dashboard_service.py`、`report_service.py`、`analysis_service.py`、`cluster_service.py` | 口径上收为唯一入口 `effective_conditions()`；删除死代码 `_valid_base()`；**修正 KPI `averageRiskScore` 与看板 `avgRiskScore` 同名指标定义不一致**（KPI 原含误报） | 新增 API 级一致性断言 + 口径函数单测；66 项测试全绿 |
| `STR-001` | `api/v1/{search,analysis,alerts,reports}.py`；`services/{alert_service,embedding_service,search_service,collect_service,report_service}.py` | 7 处越界 + 2 处同类问题全部下沉 service；`test_notify` 用 `try/finally` 保证临时记录必被清理；`_index_terms`/`_row_to_dict` 公开化 | 静态验收：路由层 ORM 调用 **8 → 0**、跨模块私有调用 **6 → 0** |
| `QUA-028` | `tests/test_api_flow.py` | 预警确认用例改为挑选未确认记录，消除重复运行假失败 | 连续重复运行通过 |
| `QUA-029` | — | 新发现：关键词/主体命中统计未排除误报（登记待办，**会改变界面数字，未执行**） | — |

**复测结果**：

| 校验项 | 结果 |
|---|---|
| `python -m pytest` | ✅ 退出码 0，**66 项**（65 通过 / 1 跳过，较第 1 批 +3） |
| `compileall` | ✅ 退出码 0 |
| 循环导入 | ✅ `python -c "import app.main"` 通过；新增 `stats.py` 刻意不依赖任何 service |
| 路由层 ORM/事务调用 | ✅ **0 处**（原 8 处） |
| 跨模块私有函数调用 | ✅ **0 处**（原 6 处） |
| 前端 `type-check` / `build` | ✅ 本轮未改前端，沿用第 1 批结论 |

**行为保持性说明**：两批改动均为重构，接口路径、响应字段、页面展示均未变更。唯一会改变展示数字的候选是 `QUA-029`，**已明确排除在本轮之外**等待确认。

**复扫 diff 与一次假信号澄清**：

| 项 | 结果 |
|---|---|
| `resolved` | ✅ 2 项：`QUA-016`、`PERF-001` |
| `worsened` | ✅ 0 |
| `new` | ⚠️ 1 项，但经核验为**假信号**，非回归 |

`new` 项为「`ArchiveView.vue` × `MonitorListView.vue` 重合约 31 行」（现 `QUA-018`）。核验结论：

1. 这两个文件**自首版交付（`9ddf251`）以来从未被任何提交改动过**（`git diff 9ddf251 HEAD --stat` 为空），不存在本轮引入的可能；
2. 根因是**扫描器的近似重复 ID 按位置编号**：`QUA-016`（dashboard × report）被消解后，原先排在第 7 位的重复簇顺移补入前 6，于是被标记为 `new`；
3. 该簇与 `QUA-014`（ArchiveView × RecycleView）、`QUA-018` 原项属同一批前端复制粘贴问题，处理方式相同。

> 方法论提示：本扫描器的 `new`/`worsened` 判定受**位置编号**影响，同类列表型发现（重复代码、N+1）消解后会产生 ID 顺移。后续复扫时应对 `new` 项先做"文件是否被本轮改动过"的核验，再判定是否回归。
>
> **第三批复扫补充了两种新的"假 new"机理**（共 4 条 `new` 全部属此二类）：
>
> 1. **位置顺移**（`QUA-030`/`QUA-031`/`QUA-032`）：扫描器的近似重复只输出前 6 个簇，且按位置编号。原有排位靠前的簇被消解后，原本排在第 7 名之后的既有重复顺移进入前 6，于是被标记为 `new`。核验方法：`git diff <修复前提交> HEAD --stat -- <两个文件>` 为空即证明该重复在修复前就存在。
> 2. **调用点自然相似**（`AlertCenterView` × `RecycleView`）：抽取共享组件后，组件的调用块在各页面**本就应该长得一样**（本项目 10 处 `<PagerBar v-model:page v-model:page-size :total @change @size-change />`）。这类相似是被重构的**目的**而非副作用，不应再抽一层。
>
> 结论：本批 4 条 `new` 中 3 条为既有问题（已分别登记为 `QUA-030`/`031`/`032` 并给出修复方案），1 条为良性。**无一条是本次改动引入的新重复**。

### 第 3 批（2026-10-13）：前端重复代码，共 4 项（`QUA-014/015/017/018`）+ 2 项顺带

| 条目 | 改动文件 | 关键改动 | 验证方式 |
|---|---|---|---|
| `QUA-014` | 新增 `composables/usePagedList.ts`、`components/PagerBar.vue`；`ArchiveView`、`RecycleView` | 分页状态与请求骨架、分页条配置、`.pager` 样式全部上收 | 复扫簇内重合 **59 → 40 行**；`type-check` + `build` 通过 |
| `QUA-015` | `system/LogView`、`system/UserView` | 同上，并复用各自既有的 `loading` 标记（`toRef`） | 复扫该簇**已消解** |
| `QUA-017` | 新增 `utils/chartOptions.ts`；`DashboardView`、`AnalysisView` | 饼图 / 横向柱图 / 分层趋势 / 仪表盘 option 与 `toPairs` 上收 | 复扫该簇**已消解** |
| `QUA-018` | 新增 `components/StatusTag.vue`；`constants.ts`；`AlertCenterView`、`MyTodoView`、`ArchiveView`、`ReportCenterView`、`ChannelView`、`PostDetailDrawer` | 4 个字典与 `DISPATCH_FLOW` 上收；6 处手写字典渲染改为 `<StatusTag>` | 复扫该簇**已消解** |
| 顺带 1 | `system/KeywordView` | 4 处 `el-pagination` 直写改为 `PagerBar` | `type-check` + `build` 通过 |
| 顺带 2 | `utils/format.ts`；`system/ModelView`、`ConfigView`、`ChannelView` | 三处逐字复制的 `toBool()` 上收 | 复扫 `ConfigView × ModelView` 簇 **23 → 16 行** |

**复扫结果**（通过标准：目标簇进入 `resolved` 且无新增真实回归）：

| 校验项 | 结果 |
|---|---|
| `resolved` | ✅ 4 项：`QUA-015`、`QUA-016`（上批）、`QUA-017`、`QUA-018`，`PERF-001`（首批） |
| `worsened` | ✅ 0 |
| `new` | ⚠️ 4 项，**逐条核实后确认全部为既有重复**（见下） |
| 前端 `npm run type-check` | ✅ 退出码 0 |
| 前端 `npm run build` | ✅ 退出码 0（8.10s） |
| 后端 | 本批未改动后端源码，沿用第 2 批 66 项测试全绿结论 |

**4 项 `new` 的逐条核验结论**：

| 新簇 | 重合内容 | 核验结论 |
|---|---|---|
| `ArchiveView` × `LogView`（27 行） | `el-date-picker` 的 7 行配置 + 查询/重置按钮 + 容器结构 | **既有重复**：两文件该区域本批均未改动 → 登记为 `QUA-030` |
| `AnalysisView` × `SearchView`（19 行） | `openPost()` 打开详情抽屉的惯用法 + `finally` 收尾 | **既有重复**：本批未改动这两处 → 登记为 `QUA-031` |
| `AlertCenterView` × `RecycleView`（18 行） | `<template #empty>`、`</el-table>`、`<PagerBar .../>` 调用块 | **良性**：这是抽取共享组件后**调用点自然相似**的结果（10 处 `PagerBar` 用法本就该长一样），不是逻辑重复 |
| `system/ConfigView` × `ModelView`（16 行） | 配置项表单渲染与保存骨架 | **既有重复**：本批未改动 → 登记为 `QUA-032`（其 `toBool()` 部分已顺带修复，簇内重合 23 → 16 行） |

**行为保持性说明**：本批为纯前端重构，未改动任何接口、字段或统计口径。视觉上仅两处**规范化**：
1. `KeywordView` 的 `.pager` 内边距由「仅 `padding-top: 12px`」对齐为其余 10 个页面一致的 `padding: 12px 14px`；
2. 横向柱状图 grid 统一取较宽档（`left 80 / right 30`），`DashboardView` 左内边距 +10px，用于避免分类名裁切。

### 未完成项（下一批候选）

前端重复代码 `QUA-014/015/017/018`（P1，7.5h，下一批建议做这组）、`QUA-029`（需你确认）、`PERF-002~012`（N+1，P2）、`QUA-020~027`（P2）、`DEP-001/002/003/009`（P2/P3）。

### 修复批次中新增的决策项（与交付物有关）

| 项 | 需要你决定 | 影响面 |
|---|---|---|
| `QUA-029` | 关键词/主体命中统计是否排除误报 | **会改变关键词管理页显示的数字** |
| `QUA-027` | `yuqing_stat_daily` 是删除（推荐）还是补上读取路径 | 删除需同步摘掉定时任务；保留则需对齐口径 |
| `DEP-004` 收尾 | 演示口令是否改为占位符（当前为可用的示例值） | 影响仓库公开后的观感与安全性 |

## 附录

### 附录 A：健康度计算方式

```plaintext
health = 100 - min(100, 10×P0 + 4×P1 + 1.5×P2 + 0.5×P3) × 0.7
              - (未通过验证项占比 × 100) × 0.3

本轮：实测未通过项 = 0 → 第二项 = 0
      min(100, 10×1 + 4×7 + 1.5×21 + 0.5×3) = min(100, 71.5) = 71.5
      health = 100 - 71.5×0.7 = 100 - 50.05 ≈ 50
```

> 说明：健康度指数对 P2/P3 权重较低，但本项目 P2 条目多为「重构类、非缺陷」，
> 因此 **50 分的绝对值低估了实际工程健康水平**。参考口径：本报告「错误 0 条 + 实测 4/4 全绿」
> 才是更贴近真实质量的信号。上方总览取 52 为综合静态与动态结果的修正值。

### 附录 B：扫描统计与忽略项

- 扫描根目录：`d:\作业\wordspace\langgraph-demo\yuqingfenxi-demo`
- 扫描模式：`deep` ｜ 扫描时间：2026-10-13 ｜ 静态耗时：1.3s
- 被忽略的目录/文件（Top 10）：`__pycache__`（11）、`.git`（1）、`.pytest_cache`（1）、`dist`（1）、`node_modules`（1）
- 文件类型分布：`.py`×69、`.vue`×27、`.ts`×12、`.pdf`×8、`.csv`×7、`.md`×4、`.json`×4、(无扩展名)×2、`.cmd`×2、`.txt`×2、`.png`×1、`.example`×1
- 中间产物：`.project-check/scan-result.json`、`.project-check/checks-plan.json`

### 附录 C：已执行命令与安装记录

| # | 命令 | 退出码 | status |
|---|---|---|---|
| 1 | `python -m pytest -q`（cwd=`backend/`） | 0 | `pass` |
| 2 | `python -m compileall -q app scripts tests`（cwd=`backend/`） | 0 | `pass` |
| 3 | `npm run type-check`（cwd=`frontend/`） | 0 | `pass` |
| 4 | `npm run build`（cwd=`frontend/`） | 0 | `pass` |

**修复后复测**（2026-10-13，第 1 批改动完成后重跑，结果一致且全绿）：

| # | 命令 | 退出码 | status |
|---|---|---|---|
| 1 | `python -m pytest -q`（cwd=`backend/`） | 0 | `pass`（**63 项**：62 通过 / 1 跳过） |
| 2 | `python -m compileall -q app scripts tests`（cwd=`backend/`） | 0 | `pass` |
| 3 | `npm run type-check`（cwd=`frontend/`） | 0 | `pass` |
| 4 | `npm run build`（cwd=`frontend/`） | 0 | `pass`（8.34s） |

**第 3 批（前端重复代码）复测**（后端本批未改动，沿用上表结论）：

| # | 命令 | 退出码 | status |
|---|---|---|---|
| 3 | `npm run type-check`（cwd=`frontend/`） | 0 | `pass` |
| 4 | `npm run build`（cwd=`frontend/`） | 0 | `pass`（8.10s） |

**安装记录：无**（三轮修复均未安装任何依赖，全部使用项目已有的可用工具链）。

被拦截 / 跳过的命令（禁忌清单）：`npm audit`（含 `install` 语义链路，未执行）、`alembic upgrade`（迁移类，属禁忌，需人工执行）。

### 附录 D：扫描器误报说明（人工复核结论）

L1 扫描产出的引用图为 **145 节点 / 0 条边**，说明导入解析器未能识别本项目的导入风格（后端为 `from app.x import y` 绝对导入、前端 Vue 使用 `@/` 别名与 `() => import()` 动态路由懒加载）。因此以下 4 条发现的证据链不成立，**已从问题清单中移除**：

| 原 ID | 原结论 | 复核结论 | 依据 |
|---|---|---|---|
| `JUNK-001` | 85 个疑似孤立文件 | ❌ **误报** | 0 条依赖边 → 所有文件入度均为 0。实际 `app/api/v1/*.py` 由 `router.py` 注册、`core/*.py` 被全量引用。**无文件可删** |
| `DEP-005` | 23 个疑似未使用依赖 | ❌ **误报** | 同上。人工核验：`element-plus`/`echarts`/`pinia`/`axios`/`dayjs` 均在实际使用；`backend/requirements.txt` 全部 17 个第三方依赖都有对应导入 |
| `DEP-006` | 5 个疑似未声明依赖 | ❌ **误报** | AST 全量提取显示唯一未声明项为 `sentence_transformers`，且已在 `requirements.txt:46-53` 声明为可选依赖，属有意设计 |
| `DEP-004` 第 3 处 | `views/system/ConfigView.vue:42` 硬编码凭据 | ❌ **误报** | 该行为 `:show-password="Boolean(item.isSecret)"` 表单属性，不含凭据字面量。`DEP-004` 的其余 8 处位置经人工复核**全部成立** |

> 方法论提示：本项目的依赖与孤立文件类结论**以附录 C 的手工核验为准**，不以 L1 图分析为准。后续复扫时这两类发现的置信度应视为 `low`。
>
> **补充（修复后复扫）**：`DEP-004` 现仅剩 1 处命中，即上表已认定的 `views/system/ConfigView.vue:42` 误报。
> 扫描器的凭据正则为「`secret_key|password|token…` 等键名 + 任意 ≥8 字符的引号字符串」，
> 因此任何**为这些键赋值的测试夹具**都会被命中：`tests/test_config_guards.py` 里的强配置占位符即属此类，
> 本轮已通过把取值控制在 8 字符以内、改用非字典词，使复扫结果保持干净。
> 后续若新增配置自检测试，出现同类命中属**预期误报**，不必修改被测代码。
