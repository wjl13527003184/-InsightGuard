# 舆情分析后台平台

校园/单位负面舆情分析后台系统。核心策略：**只让负面词入库**（主体词 + 负面触发词组合命中才采集入库），
并在其之上提供情感倾向分析、热点话题聚类、传播路径与影响力分析、趋势可视化、关键词与语义检索、
多维统计报表、分级预警与闭环派单处置、角色权限与操作审计能力。

- 规约文档：`specs/yuqing-analysis-platform.specs.md`（v1.1，已生效）
- 结构化提示词（过程产物）：`specs/_structured-prompt-draft.md`
- 参考材料：`舆情监控系统-完整说明书.pdf`、`校园舆情分析工作流.png`、`code/舆情监控工作流V2.py`

---

## 1. 技术栈

| 层 | 技术 |
| --- | --- |
| 后端 | Python 3.11+ / FastAPI / SQLAlchemy 2.x / Pydantic v2 / PyMySQL / APScheduler |
| 前端 | Vue 3 / Vite / TypeScript / Element Plus / Pinia / Vue Router / ECharts（按需引入） |
| 数据库 | MySQL 8（`127.0.0.1:3306`，`root` / `123456`，库名 `yuqingfenxi`，utf8mb4） |
| AI | 规则引擎（jieba 分词 + 词典权重 + 传播热度）+ DeepSeek 增强，可自动降级 |
| 语义检索 | 本地 `bge-small-zh`（可选依赖）或零依赖哈希向量兜底 |

---

## 2. 快速开始

### 2.1 初始化数据库

```bash
cd backend
python -m pip install -r requirements.txt          # 首次安装依赖
python scripts/init_db.py                          # 建库 + 建表(34 张) + 种子数据（幂等）
python scripts/init_db.py --with-demo 300           # 可选：同时生成 300 条演示舆情
```

### 2.2 启动后端

```bash
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- 接口文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/health>

可选：复制 `backend/.env.example` 为 `backend/.env`，配置 `DEEPSEEK_API_KEY`、SMTP、预警阈值等。

### 2.3 启动前端

```bash
cd frontend
npm install
npm run dev            # http://127.0.0.1:5173 （已配置 /api 代理到 8000）
```

生产构建：`npm run build`，产物在 `frontend/dist`。后端启动时会自动挂载该目录，可直接以 8000 端口访问整套系统。

### 2.4 默认账号（密码均为 `admin123`）

| 账号 | 角色 | 主要能力 |
| --- | --- | --- |
| `admin` | 超级管理员 | 全部功能，含系统管理、用户/角色/配置、日志审计 |
| `analyst` | 舆情分析员 | 分析、聚类、检索、报表生成与导出、导入与造数 |
| `operator` | 处置/值班人员 | 我的待办、工单流转与归档、预警确认、误报标记 |
| `viewer` | 只读访客 | 看板、监控列表、分析详情、预警与报表只读查看 |

> 首次登录后请在「个人中心」修改密码。

---

## 3. 目录结构

```
yuqingfenxi-demo/
├── specs/                                   # SDD 规约（需求、数据模型、接口契约、验收标准、任务拆解）
├── backend/
│   ├── app/
│   │   ├── core/          # 配置、日志(traceId)、错误码、统一响应、安全、时区、依赖与 RBAC
│   │   ├── db/            # 引擎与会话、声明基类与通用字段
│   │   ├── models/        # 34 张表：系统/关键词/舆情/预警派单/任务统计
│   │   ├── services/      # 匹配、打分、分析、采集、预警、派单、聚类、传播、看板、报表、检索、AI
│   │   ├── api/v1/        # 12 个路由模块（前缀 /api/v1，统一响应体）
│   │   ├── tasks/         # 线程池与定时任务调度
│   │   └── main.py        # 应用入口：统一异常、traceId、静态资源托管
│   ├── scripts/           # init_db.py / fix_stuck_tasks.py
│   ├── tests/             # 单元测试 + 端到端验收测试
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── api/           # Axios 封装 + 全部接口（与规约第 6 章一一对应）
│       ├── components/    # StatCard / ChartCard / RiskTags / 传播图谱 / 详情抽屉 / AI 问答
│       ├── layouts/       # 响应式主布局（侧边栏 + 消息 + 主题）
│       ├── views/         # 看板、监控列表、分析、检索、预警、报表、归档、回收站、系统管理（7 页）
│       ├── stores/        # 用户与权限、应用偏好
│       └── utils/         # 字典配色、格式化
└── code/                  # 参考实现（LangGraph 教学脚本，非运行依赖）
```

---

## 4. 功能对照

### 4.1 六大界面模块

| 模块 | 页面 | 关键能力 |
| --- | --- | --- |
| 数据看板 | `DashboardView` | 趋势折线（7/30 天）、情绪指数仪表盘、热度榜 Top5、概览卡片、最近舆情、快捷 AI 问答、30 秒轮询 |
| 监控列表 | `MonitorListView` / `MyTodoView` / `ArchiveView` / `RecycleView` | 多条件筛选 + 游标分页、批量派单/忽略/归档/误报/删除、导入与造数、明细导出、我的待办、归档中心、回收站 |
| 分析详情 | `AnalysisView` / `SearchView` | 情感与等级分布、话题聚类（异步任务 + 进度）、传播图谱与 KOL、向量化状态、关键词 + 语义检索 |
| 预警中心 | `AlertCenterView` | 预警列表与确认、分级规则编辑、值班表、通道连通性测试、发送记录与失败重试 |
| 报表中心 | `ReportCenterView` | 日报/周报/自定义区间/明细导出，xlsx / csv / pdf（中文字体已内置），异步任务与失败重跑 |
| 系统管理 | `system/*` | 关键词设置（主体词/负面词/组合规则/白名单/AI 推荐）、模型与灵敏度、通知通道、用户、角色权限矩阵、操作日志审计、系统参数 |

### 4.2 核心机制

- **只让负面词入库**：jieba 按词匹配（避免「坑」命中「坑位」）+ 同句或 30 字窗口 + 否定抑制（「不难吃」不入库）+ 白名单豁免；灵敏度 1/2/3 控制触发阈值。
- **只让负面词入库**的统计口径统一为「未软删除 且 非误报」；误报会撤回其已产生的预警记录并进入反馈池供调优。
- **风险分与等级唯一口径**：`0-49 轻微抱怨 / 50-69 明显投诉 / 70-89 明显投诉 / 90-100 重大危机`。
- **分级预警**：区间左闭右开、最高档闭区间；同事件 30 分钟静默期（唯一索引原子去重），静默期内等级升高允许补发一次；值班表轮询 + 无人值班兜底接警。
- **AI 降级**：未配置 `DEEPSEEK_API_KEY`、超时、限流、熔断或返回非法 JSON 时，自动回落规则打分并标注 `model_version=rule-fallback`，不阻塞入库。
- **异步任务**：导入、造数、聚类、向量化、报表均落任务表并支持进度查询与失败重跑；进程重启后的滞留任务可用 `python scripts/fix_stuck_tasks.py` 清理。

---

## 5. 验证与测试

```bash
cd backend
python -m pytest -q                 # 单元 + 端到端：53 passed, 1 skipped（游标分页数据量不足时跳过）
python scripts/smoke_test.py        # 真实启动服务并依次调用 23 个关键接口，全部通过
python scripts/fix_stuck_tasks.py   # 运维：清理进程重启后滞留的 queued/running 任务
python scripts/reset_alert_rules.py # 运维：把分级预警规则恢复为说明书默认口径（50/70/90）
```

- 单元测试：`tests/test_matcher.py`（按词匹配、否定抑制、白名单、灵敏度阈值、窗口限制）、`tests/test_scoring.py`（等级映射、阈值开闭区间、传播趋势、确定性）。
- 端到端测试：`tests/test_api_flow.py`，覆盖 AC-001 ~ AC-015 抽样，含导入过滤与错误明细、误报与软删除、派单闭环与时间线、看板、检索、聚类、报表（含 PDF 中文字体）、配置密钥掩码、乐观锁冲突、批量逐条结果、操作日志。

手工验收建议：登录 `admin` → 「监控列表 → 模拟造数」生成 300 条 → 观察只有负面命中入库、预警中心产生分级预警、看板图表更新 → 派单后以 `operator` 登录在「我的待办」流转并归档 → 在「报表中心」导出 PDF/Excel。

---

## 6. 配置说明（backend/.env）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `DB_*` | 127.0.0.1/3306/root/123456/yuqingfenxi | 数据库连接 |
| `SECRET_KEY` | 开发默认值 | **生产必须修改**：用于 JWT 签名与密钥加密存储 |
| `DEEPSEEK_API_KEY` | 空 | 留空即进入纯规则模式，界面显示「AI 增强未启用」 |
| `IMPORT_MAX_FILE_MB` / `IMPORT_MAX_ROWS` / `IMPORT_ASYNC_THRESHOLD_ROWS` | 20 / 100000 / 2000 | 导入上限与异步阈值 |
| `DEFAULT_SILENCE_MINUTES` | 30 | 预警静默期 |
| `STAT_MATERIALIZE_MINUTES` | 5 | 看板统计预聚合物化周期 |
| `EMBEDDING_PROBE_BGE` | false | 是否在启动时探测本地语义模型（需已安装 `sentence-transformers` 且模型已缓存）。false 时使用零依赖哈希向量，请求路径零阻塞 |
| `EMBEDDING_PROBE_TIMEOUT_SECONDS` | 30 | 模型探测看门狗超时，超时即判定不可用并回落哈希向量 |

---

## 7. 已知边界（本期范围外）

- 不实现真实全网爬虫与反爬突破，采集适配器仅为可插拔协议与占位登记。
- 不接入真实短信与电话外呼网关：模拟发送同样落库并标记 `isSimulated`，SMTP 配置后邮件可真实发送。
- 不做多租户与组织隔离，不做移动原生 App（仅响应式 Web，断点 1440/1024/768/375）。
- 语义检索默认使用零依赖哈希向量兜底；安装 `sentence-transformers` 后自动切换为 `bge-small-zh` 真语义模型。
