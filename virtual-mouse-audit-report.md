# 虚拟鼠标点击全链路可执行性验证报告

- 目标项目：`yuqingfenxi-demo`（校园舆情分析平台，Vue3 + FastAPI + MySQL）
- 目标版本：`18f159e`（工作区干净）
- 审计日期：2026-10-20
- 审计对象：`http://127.0.0.1:8000`（后端托管 `frontend/dist` 生产构建）
- 安全模式：**readonly 只读**（破坏性操作一律跳过并登记）
- 覆盖范围：主流程优先（未登录登录页 + 已登录 5 个核心页面）

---

## 一、环境信息

| 项 | 值 |
|---|---|
| 操作系统 | Windows 11 `10.0.22631` (AMD64) |
| Python | 3.12.0 |
| 浏览器 | Microsoft Edge `Edg/155.0.4283.62`（Chromium 内核，CDP 1.3） |
| 浏览器路径 | `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe` |
| 视口 | 1440×900 @1x（无头模式），另执行 1024×768 复扫 |
| 屏幕 | 1024×768（物理机） |
| 后端 | `uvicorn app.main:app --host 127.0.0.1 --port 8000`，`/health` 返回 200 |
| 数据库 | MySQL 8 `127.0.0.1:3306`（连接正常） |
| 登录账号 | `admin` / `admin123`（超级管理员），token 由 `POST /api/v1/auth/login` 签发 |
| 审计工具 | `virtual-mouse-audit`（虚拟鼠标：`Input.dispatchMouseEvent` 真实派发，非 `element.click()`） |

> 登录态通过真实鼠标事件在登录页逐字符输入账号口令后点击「登 录」建立，并持久化在独立浏览器 profile 中；每个页面开跑前重新登录，避免 120 分钟令牌过期导致重定向干扰结果。

---

## 二、执行摘要

| 指标 | 数值 |
|---|---|
| 覆盖页面 | 6 个（登录页、数据看板、监控列表、预警中心、我的待办、报表中心） |
| 发现可交互元素 | 325 个 |
| 真实鼠标点击动作 | 157 次（其中 10 次判定「无响应」，复核后 9 次为误报） |
| 只读模式跳过的破坏性操作 | 190 项 |
| 扫描阶段总耗时 | 673 秒（约 11 分钟） |
| 原始问题记录 | 191 条（阻塞 5 / 严重 24 / 一般 140 / 建议 22） |
| **复核后真实问题** | **3 条自动命中 + 2 条人工发现 = 5 项**（无阻塞级） |
| 复核后误报 | 166 条（87%） |
| 需人工确认 | 22 条（4 类规则） |
| 主链路 E2E 冒烟 | 6 条路由全部正常渲染；详情抽屉可打开可关闭；50 个请求 0 报错 |

**结论：主链路可执行、无阻塞缺陷。** 自动扫描报出的 5 条「阻塞」经证据复核全部为首屏扫描时机导致的误报；真正值得处理的是**报表中心任务列表的历史失败记录把原始异常暴露给用户**，以及若干可访问性/文案细节。

> 第二次复核（第十四节 R1）进一步把 GEN-001 与 SUG-001 判定为误报、确认 SEV-001 为历史数据问题，真问题最终收敛为 **4 条**，并已全部修复。

### 2.1 主链路 E2E 冒烟（独立 CDP 采集）

| 页面 | 路由 | 渲染文本长度 | 标题 | 结论 |
|---|---|---|---|---|
| 数据看板 | `#/dashboard` | 1143 | 数据看板 - 舆情分析后台平台 | ✅ |
| 监控列表 | `#/monitor` | 2960 | 监控列表 - 舆情分析后台平台 | ✅ |
| 舆情详情（抽屉） | `#/monitor` | 3417（抽屉打开后） | — | ✅ 可开可关 |
| 预警中心 | `#/alert` | 2792 | 预警中心 - 舆情分析后台平台 | ✅ |
| 我的待办 | `#/monitor/todo` | 2635 | 我的待办 - 舆情分析后台平台 | ✅ |
| 报表中心 | `#/report` | 1614 | 报表中心 - 舆情分析后台平台 | ✅ |

| 采集项 | 结果 |
|---|---|
| 控制台 error / assert | 0 |
| 未捕获异常 `Runtime.exceptionThrown` | 0 |
| 网络响应 ≥400 | 0（共 50 个请求） |
| 请求失败 `Network.loadingFailed` | 0 |
| 浏览器日志 warning/error | 0 |
| 导航耗时（`domContentLoadedEventEnd`） | 94 ms |

---

## 三、执行路径与操作步骤

```text
1. 环境探测 → 浏览器/分辨率/CDP 能力
2. 启动后端（127.0.0.1:8000，托管 dist）→ /health 200
3. 真实鼠标登录：输入 admin / admin123 → 点击「登 录」→ 落到 #/dashboard
4. 逐页审计（每页 layout → click → scroll [→ boundary]）
   4.1 #/login（未登录，独立临时 profile）
   4.2 #/dashboard
   4.3 #/monitor（含 boundary 边界注入）
   4.4 #/alert
   4.5 #/monitor/todo
   4.6 #/report
5. 关键结论人工复验（真实鼠标点击 + elementFromPoint + 几何测量）
6. 主链路 E2E 冒烟 + 错误/网络全量采集
7. 报告渲染与证据归档
```

阶段说明：

- `layout`：元素清单 + 尺寸/遮挡/溢出/截断/重叠几何扫描
- `click`：逐元素派发悬停/左键/双击/右键/拖拽，比对 DOM/网络/导航/状态响应
- `scroll`：滚动遍历、懒加载、裂图、水平溢出
- `boundary`：空数据、超长文本、特殊字符（含 XSS / SQL 注入载荷）、极端数值、必填为空

---

## 四、阻塞级问题

**复核结论：0 条真实阻塞。** 自动扫描报出 5 条 `ERR-008`（登录页除外，其余每页 1 条），全部为首屏扫描时机问题。

| 规则 | 原始记录 | 复核结论 | 证据 |
|---|---|---|---|
| ERR-008 ×5 | 「首屏可见文本仅 0 字符，DOM 元素 12 个」 | ❌ **误报**：扫描发生在 `load` 事件后、Vue 挂载前，截图纯白（`evidence/001-blank-page.png`），~1s 内即完成渲染 | `run-*/evidence/001-blank-page.png` |

> 附带的可改进点见「六、建议」第 3 条：首屏无骨架屏/加载态，弱网或冷启动时会短暂白屏。

---

## 五、严重级问题

**自动扫描 24 条，复核后 1 条为真实问题（由页面实测发现，非规则命中）。**

### SEV-001 报表中心：120 条报表任务全部失败，且把原始异常文本直接展示给用户

- **分级**：严重（功能可用但结果错误 + 信息暴露）
- **位置**：`#/report` → 报表任务列表 → 「失败原因」列
- **证据**：`evidence/e2e-report.png`、`run-report/evidence/032-scroll-bottom.png`
- **预期**：任务失败时展示可理解的业务化原因（如「生成超时，请重试」），并保留 traceId 供排查
- **实际**：分页共 120 条任务，状态全部为「失败」，失败原因直接输出底层异常：
  - `(pymysql.err.OperationalError) (...)`
  - `type object 'AlertSendLog' has ...`
  - `任务滞留超过 0 分钟，已由运维中断`
- **复现步骤**：
  1. `admin` 登录 → 左侧「报表中心」
  2. 查看「报表任务」表格「失败原因」列
- **最小复现条件**：存在 `status=failed` 的报表任务记录即可复现（当前演示库 120 条全部命中）
- **置信度**：高（截图 + 表格 DOM 实测）
- **备注**：这批失败记录产生于 2026-10-12，其中「滞留超过 0 分钟」来自运维脚本 `backend/scripts/fix_stuck_tasks.py --minutes 0`（脚本未做下界校验）；`pymysql` / `AttributeError` 属于生成链路历史异常。是否需要重跑修复属**产品决策**，不在本次只读审计范围内。

---

## 六、一般级问题

### GEN-001 「失败原因」列超长文本无截断策略

- **位置**：`#/report` 报表任务表 → 失败原因列
- **预期**：长文本单行省略 + `title`/tooltip 查看全文，或固定列宽 + 换行
- **实际**：`(pymysql.err.OperationalError) (...)` 等原始异常文本直接铺满该列并挤压相邻列，256 字符后仍在单元格内溢出
- **证据**：`evidence/e2e-report.png`
- **复现**：登录 → 报表中心 → 观察失败原因列
- **置信度**：高

### GEN-002 运维脚本允许 `--minutes 0`，产生无意义文案

- **位置**：`backend/scripts/fix_stuck_tasks.py:44`
- **预期**：`--minutes` 设下界（如 ≥5）或拒绝非法值
- **实际**：`--minutes 0` 会写入「任务滞留超过 0 分钟，已由运维工具标记为失败」，该文案已出现在 120 条历史任务里
- **置信度**：高（代码定位 + 页面文案对应）

---

## 七、误报口径（务必先读，避免按扫描结果直接改代码）

191 条原始记录中 **166 条为工具启发式误报**，已逐类用真实鼠标复验：

| 规则 | 数量 | 复核结论 | 复验证据 |
|---|---|---|---|
| LAY-001 | 117 | ❌ 误报。「尺寸 0x0」的是**折叠态**的二级菜单项。点击「系统管理」后同一批 `li` 从 `0x0` 变为 `219×50` | `tools/verify_menu.py` → `verify_menu.json` |
| LAY-003 | 14 | ❌ 误报。「输入框中心被 span/div 遮挡」不成立：中心点 `elementFromPoint` 命中 `INPUT.el-input__inner` 自身，点击后 `document.activeElement` 为该输入框 | `verify.json.input_probe` / `input_after_click` |
| FUN-001 | 10 | ❌ 误报。「点击无响应」的判定只看文本/属性差异，漏了几何变化。点击「系统管理」→ 子菜单展开；点击「舆情列表」→ 当前已在该页，本就不应有跳转 | `verify_menu.json`、`verify.json.sidebar_after` |
| LAY-002 | 9 | ❌ 误报。`opacity:0` 的是 Element Plus 原生 `radio`，视觉由 `.el-radio__inner` 呈现，属组件库标准实现 | `run-report/evidence/*`、`verify_a11y.json.inputs` |
| FUN-006 | 6 | ❌ 误报。右键无自定义菜单是 Web 后台的常规行为，非需求 | `run-*/report.md` |
| ERR-008 | 5 | ❌ 误报。SPA 挂载前扫描（见第四节） | `evidence/001-blank-page.png` |
| BND-001 | 3 | ❌ 误报。判定「渲染 0 行且无空态」的容器实际为表头 `th`；真实表格有 20 行数据 | `verify.json.monitor.tables` |
| FUN-004 | 2 | ❌ 误报。禁用按钮点击后无新标签页、无对话框、无副作用 | `verify_a11y.json.tabs_after_disabled_click` |

> 合计：117 + 14 + 10 + 9 + 6 + 5 + 3 + 2 = 166 条。

---

## 八、建议级问题

### SUG-001 报表表单 3 个输入框无可访问名称

- **位置**：`#/report` 生成报表表单（`el-id-*-41` / `-42` / `-44`）
- **预期**：`placeholder` / `aria-label` / `<label for>` 至少其一
- **实际**：三者皆空（同页其余 6 个输入框均有 placeholder 或 label）
- **证据**：`verify_a11y.json.inputs`（`named=false` 的 3 条）
- **影响**：屏幕阅读器无法朗读字段名，且无 `title` 提示
- **置信度**：高

### SUG-002 详情抽屉「原文链接」缺少 `rel="noopener"`

- **位置**：`frontend/src/components/PostDetailDrawer.vue:35`，`<el-link :href="detail.url" target="_blank">原文链接</el-link>`
- **预期**：`target="_blank"` 搭配 `rel="noopener noreferrer"`，避免新页面通过 `window.opener` 反向操控
- **实际**：未声明 `rel`
- **证据**：源码定位 + `evidence/e2e-detail-drawer.png`
- **置信度**：高（代码级）

### SUG-003 首屏无骨架屏，冷启动有短暂白屏

- **现象**：`load` 后约 1s 内 `document.body.innerText` 为 0 字符，页面纯白
- **预期**：`index.html` 内置 loading 占位或路由级骨架屏
- **证据**：`run-*/evidence/001-blank-page.png`
- **置信度**：中（渲染时机由 `wait_ready` 判定，真实用户感知需人工确认）

### SUG-004 一级菜单悬停反馈弱

- **位置**：侧边栏「分析详情」「系统管理」等 `el-sub-menu` 标题
- **现象**：悬停前后样式指纹一致，无 `title`/`aria-label`，`cursor` 非 `pointer`
- **置信度**：中（属视觉细节，需人工确认）

---

## 九、需人工确认清单（只读模式无法真实触发，共 22 条 + 46 项交互项）

| 编号 | 规则 | 待确认内容 | 人工操作步骤 |
|---|---|---|---|
| H-01 | BND-014 | 「生成报表」等破坏性操作是否有二次确认、可取消、无默认危险按钮 | 沙箱环境点击「生成报表」→ 观察确认弹窗文案与按钮顺序 |
| H-02 | BND-014 | 「标记误报」「一键派单」「标记已回复」是否有二次确认与不可逆提示 | 详情抽屉底部三个按钮逐个点击（沙箱） |
| H-03 | FUN-011 | 报表任务「重跑」点击后**新开标签页**是否为设计预期 | 报表中心 → 任一任务「重跑」→ 观察浏览器标签页行为 |
| H-04 | LAY-006 | 预警/待办页表格内容宽于容器（横向滚动）是否为设计 | 缩到 1024 宽度观察是否出现双层滚动条 |
| H-05 | FUN-005 | 一级菜单悬停视觉反馈是否满足设计稿 | 人工 hover 侧边栏各分组标题 |
| H-06 | — | 6 个视图的舆情详情抽屉视觉/信息密度（含图表渲染） | 监控列表/预警/待办/归档/回收站逐个打开「详情」 |
| H-07 | — | 「AI 研判结论」中 `处置建议: -` 为空是否合理 | 打开任一详情抽屉查看 AI 区块 |
| H-08 | — | 登录页 4 个快捷账号（analyst/operator/viewer）权限差异 | 用各账号登录对比菜单可见性 |

> 完整 22 条人工确认项（含选择器与期望）见 `run-*/summary.json` 的 `manual_checks` 字段；只读模式跳过的 190 项破坏性操作见同文件 `skipped` 字段。

---

## 十、审计工具与流程说明（透明披露）

1. **审计 CLI 存在导航超时单位缺陷**：`lib_browser.Page.navigate()` 把毫秒值（25000）传给以**秒**为单位的 `wait_event()`，等价于等待约 6.9 小时。对 hash 路由 SPA（本项目的 `createWebHashHistory`）而言，`Page.navigate` 到同一文档不会触发 `loadEventFired`，导致审计长时间卡死。
   - 处理方式：在**审计侧**新增包装脚本 `.virtual-mouse-audit/tools/shim_audit.py` 修正超时单位（6s 封顶 + 同文档导航视为完成），**未修改被审计项目任何代码**。
2. **控制台/网络证据缺失**：该 CLI 版本未产出 `console.jsonl` / `network.jsonl`（仅 `report.md` 中声明「0 报错」）。为避免「无数据即无问题」的假结论，另行用 CDP `SessionRecorder` 采集了 6 条路由的完整控制台/异常/网络事件（见 2.1）。
3. **只读模式的代价与一次漏网**：190 项破坏性操作（删除/派单/生成/导出/退出登录等）被安全策略跳过；但**「重跑」按钮未被跳过规则覆盖**——报表页 click/boundary 阶段共触发 10 次 `POST /api/v1/reports/{id}/retry`（192~201 号任务，均已重新生成成功）。这是本轮审计对数据的唯一副作用，详见第十四节 AUD-001。
4. **单角色覆盖**：本轮仅验证 `admin`。`analyst` / `operator` / `viewer` 三种角色的菜单裁剪与越权拦截未覆盖。

---

## 十一、证据索引

> `.virtual-mouse-audit/` 已加入 `.gitignore`（截图与浏览器 profile 体积大、可重新生成）。本报告随仓库入库，证据保留在本地审计目录；需要复核时按第十二节步骤重跑即可复现。

| 产物 | 路径 |
|---|---|
| 结构化问题清单（合并 191 条） | `.virtual-mouse-audit/findings.json` |
| 分类聚合视图 | `.virtual-mouse-audit/summary-grouped.txt` |
| 各页原始报告 | `.virtual-mouse-audit/run-{login,dashboard,monitor,alert,todo,report}/report.md` |
| 各页统计摘要 | `.virtual-mouse-audit/run-*/summary.json` |
| 页面截图（审计过程） | `.virtual-mouse-audit/run-*/evidence/*.png` |
| 主链路 E2E 截图 | `.virtual-mouse-audit/evidence/e2e-*.png` |
| E2E 事件采集结果 | `.virtual-mouse-audit/e2e.json` |
| 关键结论复验数据 | `.virtual-mouse-audit/verify.json`、`verify_menu.json`、`verify_a11y.json` |
| 环境探测 | `.virtual-mouse-audit/env.json` |
| 审计配置（只读） | `.virtual-mouse-audit/audit.login.json`、`audit.main.json` |

---

## 十二、复现步骤附录

### A. 复现 SEV-001（报表任务失败原因暴露原始异常）

```text
1. 启动后端：cd backend; python -m uvicorn app.main:app --port 8000
2. 浏览器打开 http://127.0.0.1:8000 → 用 admin / admin123 登录
3. 左侧菜单「报表中心」（#/report）
4. 观察「报表任务」表格「状态 / 失败原因」两列
预期：友好错误文案；实际：状态全部「失败」，原因含 pymysql / AttributeError 原文
```

### B. 复现 GEN-001（长文本挤压）

```text
同上路径，观察「失败原因」列宽度与相邻列（创建时间 / 操作）是否被挤压
```

### C. 复现 SUG-001（输入框无可访问名称）

```text
报表中心 → 生成报表表单 → F12 检查 el-id-*-41/-42/-44 三处 input
确认 placeholder / aria-label / label[for] 均为空
```

### D. 复现 LAY-001 / FUN-001 误报判定（验证「0x0 与无响应」实为折叠菜单）

```text
1. 打开 #/report
2. 控制台执行：[...document.querySelectorAll('aside li')].map(li => li.innerText.trim() + ':' + Math.round(li.getBoundingClientRect().height))
   → 「关键词设置」等二级项高度为 0
3. 真实点击「系统管理」→ 再次执行 → 二级项高度变为 50
```

### E. 复现 ERR-008 误报（首屏白屏为挂载前状态）

```text
清缓存硬刷新 #/monitor，观察首帧为白屏、约 1s 内出现侧边栏与列表
（审计首次扫描即发生在该窗口内）
```

---

## 十三、结论与建议动作

| 优先级 | 动作 | 说明 |
|---|---|---|
| P1 | 报表任务错误信息业务化 | 落库只存错误码 + traceId，前端按码映射文案；原始异常仅进日志（与项目“密钥/手机号不进日志”的脱敏约定同源） |
| P2 | 失败原因列截断 + tooltip | 单行省略 + `title`，避免挤压「创建时间/操作」列 |
| P2 | 清理/重跑 120 条失败任务 | 历史数据，需产品确认是否重跑或标记归档 |
| P3 | `fix_stuck_tasks.py` 增加 `--minutes` 下界校验 | 避免「滞留超过 0 分钟」类文案 |
| P3 | 报表表单补齐可访问名称 + 原文链接加 `rel="noopener"` | 低成本 a11y/安全加固 |
| P3 | 首屏骨架屏 | 降低冷启动白屏感知 |
| — | **不要**按 LAY-001 / LAY-003 / FUN-001 / BND-001 的原始结论改代码 | 166 条误报已在第七节逐类证伪 |
| — | 补齐多角色（analyst/operator/viewer）与破坏性操作（沙箱）两轮审计 | 本轮只读 + 单角色，覆盖存在缺口 |

> 审计阶段（第一至十三节）只做验证与取证、未改动项目代码；第十四节记录的代码修复为审计后的独立批次，已按项目纪律跑完 `ruff` + `pytest` + `vue-tsc` + `build` 回归。

---

## 十四、复核修订与修复记录（R1，2026-10-20）

### 14.1 复核修订（对前十三节的更正）

| 编号 | 原结论 | 修订后结论 | 依据 |
|---|---|---|---|
| GEN-001 | 失败原因列超长文本无截断 | ❌ **误报**：列模板已声明 `show-overflow-tooltip`，实测单元格 `text-overflow: ellipsis; white-space: nowrap` | `verify_fix.json.error_cell` |
| SUG-001 | 报表表单 3 个输入框无可访问名称 | ❌ **误报**：命中的是 Element Plus `el-select` 内部输入框 `.el-select__input`，不是用户填写字段；外层 select 自身带 placeholder | `tools/probe_inputs.py` 输出的祖先链 |
| SEV-001 | 报表任务全部失败 | 🟡 **部分修订**：新任务可正常生成（审计期间 10 次重跑全部 `success`，产出 13.0 KB PDF）；120 条失败记录是 2026-10-12 的历史数据 | `report_task` 表 192~201 状态 |

修订后真实问题由 5 条收敛为：**SEV-001（已修）、GEN-002（已修）、SUG-002（已修）、SUG-003（已修）** + SUG-004（待人工确认）。

### 14.2 修复清单

| 编号 | 改动内容 | 涉及文件 | 验证方式 |
|---|---|---|---|
| SEV-001 | 新增 `describe_task_error()`：失败原因只落「业务文案 + 错误码（+ traceId）」，原始异常仅进日志 | 新增 `app/services/task_error.py`；改用点：`report_service.py`、`cluster_service.py`、`collect_service.py`（共 4 处） | 新增 `tests/test_task_error.py`（6 例，含"不得出现原始异常片段"断言） |
| GEN-002 | `--minutes` 负数直接报错；`0` 值的文案改为「任务长时间未完成（可能因进程重启中断）」 | `scripts/fix_stuck_tasks.py` | ruff |
| SUG-002 | 原文链接改用原生 `<a ... rel="noopener noreferrer">`（实测 el-link 只透传 href/target，rel 会被丢弃） | `components/PostDetailDrawer.vue` | 浏览器实测 `rel="noopener noreferrer"` 生效 |
| SUG-003 | 首屏骨架屏（内联样式 + 旋转动画，Vue 挂载时自动清除） | `frontend/index.html` | 服务端 HTML 含占位；挂载后 `正在加载舆情分析平台` 消失 |
| TEST-001 | 连业务库跑测试时打印显式提示 | `backend/tests/conftest.py` | pytest 输出 |

回归结果：`ruff` All checks passed；`compileall` 通过；`pytest` **85 passed / 1 skipped**（exit 0）；`vue-tsc --noEmit` exit 0；`vite build` 7.5s exit 0；报表页与详情抽屉 0 控制台报错、0 异常。

### 14.3 新增风险

#### TEST-001 测试直连业务库，用例会写入真实数据（P2）

- **现象**：`backend/tests` 使用 `settings` 指向的 `yuqingfenxi` 业务库；每跑一次全量用例会新增 2 条报表任务（weekly/csv + daily/pdf），并在 `backend/storage/reports/` 生成真实文件。本轮观察到 209~216 号共 8 条测试产物。
- **影响**：演示数据被测试污染、报表文件堆积；「跑一遍测试」并非零副作用。
- **建议**：独立测试库（`DB_NAME=yuqingfenxi_test`）或事务回滚夹具；本轮只加提示，未改测试架构。
- **证据**：`report_task` 209~216 + `backend/storage/reports/weekly_20261020*.csv`。

#### AUD-001 审计自身副作用（P3，已披露）

- 「重跑」不在只读跳过规则内，报表页 click/boundary 阶段触发 10 次 `POST /reports/{id}/retry`（192~201），10 条任务已重新生成且均为 `success`。
- **处置**：如需还原演示数据，可删除这批任务及其文件；审计侧已把「重跑」写入 `destructivePatterns`，避免后续审计复发。
- 附带暴露一个产品问题：**「重跑」无二次确认、无频率限制，连点即多次重新生成**，建议与 BND-014 一并处理。

### 14.4 更新后的优先级

| 优先级 | 动作 | 状态 |
|---|---|---|
| P1 | 报表/导入/分析任务错误信息业务化 | ✅ 已完成 |
| P2 | 测试库隔离（TEST-001） | ⬜ 待排期（本轮仅加提示） |
| P2 | 「重跑」二次确认或频率限制 | ⬜ 待排期 |
| P3 | `--minutes` 文案、`rel=noopener`、首屏骨架屏 | ✅ 已完成 |
