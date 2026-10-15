# 项目检查与优化报告：yuqingfenxi-demo

> 检查时间：2026-10-15 19:33:46 ｜ 检查范围：`d:\作业\wordspace\langgraph-demo\yuqingfenxi-demo` ｜ 扫描模式：`deep` ｜ 动态验证：否（仅静态分析）

## 一、总览

| 指标 | 值 | 指标 | 值 |
|---|---|---|---|
| 健康度指数 | **39 / 100**（参考值） | 扫描文件数 | 214 |
| 代码总行数 | 42,418 | 扫描目录数 | 30 |
| 问题总数 | 46 | 静态扫描耗时 | 1.9s |
| 错误 | 0 | 风险 | 24 |
| 建议 | 22 | 仓库体积 | 3.3MB |

| 优先级 | 数量 | 含义 |
|---|---|---|
| 🔴 P0 | 1 | 阻断/高危，立即处理 |
| 🟠 P1 | 6 | 高收益，本迭代处理 |
| 🟡 P2 | 34 | 改进项，计划处理 |
| 🟢 P3 | 5 | 锦上添花 |

**技术栈分布**：python（84）、other（71）、vue（30）、typescript（15）、markdown（6）、json（4）、ini（1）、toml（1）

### 与基线的对比（修复验证）

- ✅ 已解决：5 项
- 🆕 新引入：14 项
- ⚠️ 恶化：0 项
- ➖ 未变化：32 项

**已解决**：

- `QUA-015 近似重复代码：frontend/src/views/system/LogView.vue 与 frontend/src/views/system/UserView.vue 重合约 40 行`
- `QUA-016 近似重复代码：backend/app/services/dashboard_service.py 与 backend/app/services/report_service.py 重合约 33 行`
- `QUA-017 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/DashboardView.vue 重合约 33 行`
- `QUA-018 近似重复代码：frontend/src/views/AlertCenterView.vue 与 frontend/src/views/MyTodoView.vue 重合约 31 行`
- `PERF-001 backend/app/main.py 有 1 处宽泛异常被静默吞掉（except: pass）`

**新引入**：

- `QUA-017 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/system/LogView.vue 重合约 27 行`
- `QUA-018 近似重复代码：backend/scripts/init_db.py 与 backend/scripts/seed_baiyun_keywords.py 重合约 20 行`
- `QUA-019 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/MyTodoView.vue 重合约 20 行`
- `QUA-020 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/SearchView.vue 重合约 19 行`
- `PERF-008 backend/app/services/model_service.py 存在疑似 N+1 查询（1 处循环内数据库调用）`
- `PERF-011 backend/app/services/adapters/baidu_news.py 存在疑似 N+1 查询（1 处循环内数据库调用）`
- `PERF-012 backend/app/services/adapters/bilibili.py 存在疑似 N+1 查询（2 处循环内数据库调用）`
- `PERF-013 backend/app/services/adapters/tieba.py 存在疑似 N+1 查询（2 处循环内数据库调用）`
- `PERF-016 backend/scripts/normalize_platform_codes.py 存在疑似 N+1 查询（4 处循环内数据库调用）`
- `PERF-017 backend/scripts/seed_baiyun_keywords.py 存在疑似 N+1 查询（6 处循环内数据库调用）`
- `QUA-013 backend/scripts/normalize_platform_codes.py 有 1 个函数超过 80 行`
- `QUA-014 backend/scripts/seed_baiyun_keywords.py 有 1 个函数超过 80 行`
- `STR-001 单目录文件过多：backend/storage/reports/（55 个文件）`
- `JUNK-001 发现 3 个临时/备份类文件（匹配 *.log）`


## 二、实测验证结果

> ⚠️ **本轮未做动态验证**（未获授权或未提供 checks-result.json）。
> 以下结论均来自静态分析，实际运行结果可能与之不同。

## 三、错误（Error）—— 有实测或确定性证据

✅ 未发现问题。

## 四、风险（Risk）—— 条件触发即出问题

### DEP-004 发现硬编码凭据（1 处）

- **类别**：依赖与配置 ｜ **性质**：风险 Risk ｜ **优先级**：P0
- **证据**：`frontend/src/views/system/ConfigView.vue:42`
- **影响**：凭据一旦入库即视为泄露，需立即轮换；报告仅记录位置，不回显内容
- **修复动作**：
  1. 删除字面量，改为读取环境变量或密钥管理服务
  2. 在 .env.example 补占位符，把 .env 加入 .gitignore
  3. 轮换已泄露的凭据（人工执行）
  4. 清理提交历史中的敏感内容（人工确认后执行）
- **预估工作量**：1h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-016 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/RecycleView.vue 重合约 41 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/ArchiveView.vue:7`、`frontend/src/views/RecycleView.vue:7`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-017 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/system/LogView.vue 重合约 27 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/ArchiveView.vue:29`、`frontend/src/views/system/LogView.vue:23`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-018 近似重复代码：backend/scripts/init_db.py 与 backend/scripts/seed_baiyun_keywords.py 重合约 20 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`backend/scripts/init_db.py:7`、`backend/scripts/seed_baiyun_keywords.py:15`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-019 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/MyTodoView.vue 重合约 20 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/AnalysisView.vue:156`、`frontend/src/views/MyTodoView.vue:135`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### QUA-020 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/SearchView.vue 重合约 19 行

- **类别**：代码质量与重复 ｜ **性质**：风险 Risk ｜ **优先级**：P1
- **证据**：`frontend/src/views/AnalysisView.vue:426`、`frontend/src/views/SearchView.vue:260`
- **影响**：同一逻辑双份维护，修改易遗漏
- **修复动作**：
  1. 确定唯一实现位置（建议保留被更多模块引用的那份）
  2. 另一处改为导入调用，删除重复代码块
  3. 改动后运行测试确认行为一致
- **预估工作量**：1.5h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### DEP-006 疑似未声明依赖：6 个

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
- **证据**：`backend/scripts/fix_stuck_tasks.py:41`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-015 backend/scripts/init_db.py 存在疑似 N+1 查询（15 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/scripts/init_db.py:353`、`backend/scripts/init_db.py:363`、`backend/scripts/init_db.py:388`、`backend/scripts/init_db.py:409`、`backend/scripts/init_db.py:425`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-016 backend/scripts/normalize_platform_codes.py 存在疑似 N+1 查询（4 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/scripts/normalize_platform_codes.py:54`、`backend/scripts/normalize_platform_codes.py:80`、`backend/scripts/normalize_platform_codes.py:91`、`backend/scripts/normalize_platform_codes.py:116`
- **影响**：数据量增长后请求耗时线性上升
- **修复动作**：
  1. 改为批量查询（IN / join / 预取）
  2. 在循环外一次性取回所需数据后在内存关联
- **预估工作量**：2h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### PERF-017 backend/scripts/seed_baiyun_keywords.py 存在疑似 N+1 查询（6 处循环内数据库调用）

- **类别**：性能与可维护性风险 ｜ **性质**：风险 Risk ｜ **优先级**：P2
- **证据**：`backend/scripts/seed_baiyun_keywords.py:159`、`backend/scripts/seed_baiyun_keywords.py:216`、`backend/scripts/seed_baiyun_keywords.py:228`、`backend/scripts/seed_baiyun_keywords.py:244`、`backend/scripts/seed_baiyun_keywords.py:261`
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
- **证据**：`backend/scripts/normalize_platform_codes.py:39`
- **影响**：函数过长导致分支难覆盖、测试与复用困难
- **修复动作**：
  1. 按单一职责拆分为多个小函数
  2. 为拆分后的函数补单元测试
- **预估工作量**：3h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：high

### QUA-014 backend/scripts/seed_baiyun_keywords.py 有 1 个函数超过 80 行

- **类别**：代码质量与重复 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/scripts/seed_baiyun_keywords.py:127`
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

### JUNK-002 发现 98 个疑似孤立文件（无任何模块引用）

- **类别**：冗余与垃圾文件 ｜ **性质**：建议 Suggestion ｜ **优先级**：P2
- **证据**：`backend/app/api/v1/ai.py:1`、`backend/app/api/v1/alerts.py:1`、`backend/app/api/v1/analysis.py:1`、`backend/app/api/v1/auth.py:1`、`backend/app/api/v1/collect.py:1`、`backend/app/api/v1/dashboard.py:1`、`backend/app/api/v1/dispatch.py:1`、`backend/app/api/v1/keywords.py:1`
- **影响**：无人引用的文件多为历史遗留，增加维护与检索成本
- **修复动作**：
  1. 逐个确认是否为动态引用（反射/字符串导入/模板/脚本入口）
  2. 确认无用后删除，并同步清理相关测试与文档
  3. 删除前确认在 git 历史中可恢复
- **预估工作量**：1h ｜ **可自动修复**：否 ｜ **来源**：静态 ｜ **置信度**：medium

### STR-001 单目录文件过多：backend/storage/reports/（55 个文件）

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

- 引用图：214 个节点 / 0 条依赖边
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

- [ ] `QUA-016` 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/RecycleView.vue 重合约 41 行（1.5h）
- [ ] `QUA-017` 近似重复代码：frontend/src/views/ArchiveView.vue 与 frontend/src/views/system/LogView.vue 重合约 27 行（1.5h）
- [ ] `QUA-018` 近似重复代码：backend/scripts/init_db.py 与 backend/scripts/seed_baiyun_keywords.py 重合约 20 行（1.5h）
- [ ] `QUA-019` 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/MyTodoView.vue 重合约 20 行（1.5h）
- [ ] `QUA-020` 近似重复代码：frontend/src/views/AnalysisView.vue 与 frontend/src/views/SearchView.vue 重合约 19 行（1.5h）
- [ ] `DEP-006` 疑似未声明依赖：6 个（0.5h）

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
- [ ] `JUNK-002` 发现 98 个疑似孤立文件（无任何模块引用）（1h）
- [ ] `STR-001` 单目录文件过多：backend/storage/reports/（55 个文件）（2h）
- [ ] `DEP-001` 缺少 LICENSE 文件（0.2h）
- [ ] `DEP-002` 缺少 .editorconfig（0.2h）
- [ ] `DEP-003` 未发现 CI 配置（1h）
- [ ] `JUNK-001` 发现 3 个临时/备份类文件（匹配 *.log）（0.2h）


## 附录

### 附录 A：健康度计算方式

```plaintext
health = 100 - min(100, 10×P0 + 4×P1 + 1.5×P2 + 0.5×P3) × 0.7
              - (未通过验证项占比 × 100) × 0.3
```

### 附录 B：扫描统计与忽略项

- 扫描根目录：`d:\作业\wordspace\langgraph-demo\yuqingfenxi-demo`
- 扫描模式：`deep`
- 扫描时间：2026-10-15 19:33:46
- 被忽略的目录/文件（Top 10）：__pycache__（12）、.git（1）、.project-check（1）、.pytest_cache（1）、dist（1）、node_modules（1）
- 文件类型分布：.py×84、.vue×30、.pdf×27、.csv×26、.ts×15、.md×6、.xlsx×4、.json×4、(无扩展名)×3、.log×3、.cmd×2、.txt×2

### 附录 C：已执行命令与安装记录

见 `checks-result.json` 的 `results` 与 `installs` 字段；本轮如未执行任何命令，此处为无。
