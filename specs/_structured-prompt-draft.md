# 结构化提示词（草稿·供评审）

> 用于 prompt-to-sdd 流程步骤 2 → 步骤 3。评审结论不直接改写本文件，另出建议清单。

## 原始需求（用户原话，基线不可背离）

> 参考「舆情监控系统-完整说明书」开发一个功能完善的舆情分析后台系统，数据库 127.0.0.1 / root / 123456 / yuqingfenxi，在原说明书基础上做功能延伸与扩展。
> 核心功能：舆情数据采集与接入、实时舆情监控与预警、情感倾向分析、热点话题追踪与聚类、传播路径与影响力分析、舆情趋势图表可视化、关键词与语义搜索、多维度数据统计报表、用户权限与角色管理、操作日志与审计、系统配置与阈值设置、数据导出与报告生成。
> 界面包含：数据看板、监控列表、分析详情、预警中心、报表中心、系统管理。响应式设计，支持多终端。数据库表结构覆盖业务需求并预留扩展字段。性能与可维护性良好，代码结构清晰，接口规范统一。

## 已确认的采集期答案

- 技术栈：FastAPI + Vue3 + Element Plus（前后端分离，RESTful）
- 数据来源：模拟数据生成器 + CSV/Excel 批量导入，预留采集适配器接口
- AI 能力：规则打分为主 + DeepSeek 增强，可配置降级

## 参考材料已确认基线

- 核心策略「只让负面词入库」：主体词 + 负面修饰词同时出现才触发入库。
- 四层菜单：后台控制面板 / 舆情关键词设置 / 舆情列表 / 系统设置。
- AI 能力隐形融入：快捷问答、日报周报、传播路径图谱、误报反馈、情感打分。
- 分级预警 50-70 站内信邮件 / 70-90 短信 / 90+ 电话+短信+邮件；同事件 30 分钟静默期；值班表轮询。
- 现有代码 `code/舆情监控工作流V2.py`：LangGraph 单次运行脚本，内存模拟库，风险分路由（≥70 红 / 40-69 橙 / <40 蓝），可作为分析引擎的参考实现。

---

## 1. 背景与目标

- 背景：校园/单位负面舆情分散在校园墙、微博、贴吧、小红书等平台，管理员靠手工搜索与人工判断，既无过滤机制也无处置闭环；现有 LangGraph 演示脚本仅有内存模拟数据与单次运行，无法支撑日常值守。
- 目标：交付一套可本地运行的舆情分析后台系统。管理员登录后能在 5 分钟内完成「看态势 → 定位事件 → 派单处置 → 导出报告」闭环；系统只入库负面舆情，并提供情感倾向、热点聚类、传播影响力、趋势可视化、语义搜索、多维报表、多角色权限与操作审计能力。

## 2. 目标用户与使用场景

| 角色 | 场景 | 期望结果 |
| --- | --- | --- |
| 超级管理员 | 配置关键词/采集源/模型灵敏度/预警阈值与通知渠道，查看操作日志 | 系统按配置稳定运行，变更可追溯 |
| 舆情分析员 | 日常查看看板与监控列表，做情感与聚类分析、语义搜索、生成日报周报 | 快速定位爆发事件并产出报告 |
| 处置/值班人员 | 接收预警，处理派单（处理中/已回复/已忽略/误报） | 工单闭环，状态可查 |
| 只读访客 | 仅查看看板与报表 | 无处置与配置权限 |

- 使用环境：PC 为主（≥1440px），平板与手机用于查看预警与列表（响应式断点 1440/1024/768/375）。
- 数据输入时机：日常由导入任务批量接入；演示时用模拟数据生成器一键造数。

## 3. 功能范围

### Must（不做就无法验收）

| 编号 | 功能 |
| --- | --- |
| M1 | 用户可以账号密码登录，系统签发 JWT 并按角色控制菜单与接口访问 |
| M2 | 用户可以导入 Excel/CSV 舆情数据（字段映射 + 校验 + 成功/失败明细），可以用模拟数据生成器造数，系统预留采集适配器接口 |
| M3 | 用户可以维护主体词与负面触发词，配置「主体词 + 负面词」组合规则，启用/禁用关键词并查看命中统计 |
| M4 | 用户可以在监控列表按时间/平台/等级/情绪/处置状态/风险分筛选、排序、分页，并执行批量派单/批量忽略/批量导出 |
| M5 | 系统可以对入库舆情输出情感极性、情绪强度（愤怒/不满/失望）、负面等级（轻微抱怨/明显投诉/重大危机）、风险分与负面摘要 |
| M6 | 系统可以按时间窗对舆情聚类，生成话题簇（名称、关键词、热度、样本数、趋势方向） |
| M7 | 用户可以在分析详情页查看传播节点图谱、关键传播者（KOL）、平台分布与扩散趋势 |
| M8 | 用户可以在数据看板查看趋势折线、情绪指数仪表盘、实时热度 Top5、概览卡片、平台/等级分布图 |
| M9 | 用户可以按关键词检索（标题/正文/作者/平台）并进行语义相似检索 |
| M10 | 系统按分级规则触发预警（50-70 站内信+邮件 / 70-90 短信 / 90+ 电话+短信+邮件），同事件 30 分钟静默期，按值班表轮询通知对象，预警可确认与跟踪 |
| M11 | 用户可以生成日报/周报/自定义区间报表，按时间/平台/来源/等级/情绪/处置多维统计，并导出 Excel/CSV/PDF |
| M12 | 管理员可以配置模型灵敏度与速度/精度热切换、短信与 SMTP 参数、各项阈值，管理用户与角色，查看操作日志与审计 |

### Should（重要但可延后）

| 编号 | 功能 |
| --- | --- |
| S1 | 管理员可在看板使用快捷 AI 问答（今日概况/本周热点/风险预警模板 + 自由提问） |
| S2 | 用户可标记误报，误报进入反馈池供规则与词典调优，且不计入统计 |
| S3 | 支持暗色主题与演示大屏模式 |

### Could（锦上添花）

| 编号 | 功能 |
| --- | --- |
| C1 | 同一事件跨平台自动归并 |
| C2 | 站内消息中心推送预警 |

## 4. 技术栈与实现约束

- 后端：Python 3.11+、FastAPI、SQLAlchemy 2.x、Pydantic v2、Uvicorn、Alembic 迁移；认证 JWT（python-jose + passlib/bcrypt）。
- 前端：Vue 3 + Vite + TypeScript + Element Plus + Pinia + Vue Router + ECharts（含关系图）+ Axios。
- 数据库：MySQL 8，127.0.0.1:3306，root/123456，库 `yuqingfenxi`，字符集 utf8mb4；提供建表脚本与初始化种子数据。
- AI：规则/词典打分兜底（离线可跑），DeepSeek（langchain-deepseek，复用现有 pyproject 依赖）可用时用于摘要、聚类命名、智能问答；LLM 不可用时自动降级为规则结果，不阻塞入库。
- 部署：本地单机，一键启动脚本；前端构建产物可由后端托管。
- 代码结构：api/routes → services → repositories → models 分层；接口统一前缀 `/api/v1`，统一响应体 `{code,message,data,traceId}`，统一分页 `{page,pageSize,total,items}`。

## 5. 数据与接口

### 核心实体

| 实体 | 关键字段 |
| --- | --- |
| sys_user | id、username、password_hash、nickname、status、last_login_at、extra |
| sys_role / sys_permission / sys_user_role / sys_role_permission | 角色、权限码、关联表 |
| sys_operation_log | operator、module、action、target、ip、ua、params(脱敏)、result、cost_ms、created_at |
| sys_config / sys_dict | 配置键值、字典类型与项 |
| monitor_subject / monitor_negative_word / monitor_keyword_rule | 主体词、负面词、组合规则、灵敏度阈值、hit_count |
| yuqing_source | 平台名称、类型、权重 |
| yuqing_post | title、content、author、platform、url、publish_time、collect_time、likes、comments、shares |
| yuqing_analysis | polarity、emotion_level、negative_level、risk_score、negative_summary、cluster_id、spread_trend、model_version、is_false_positive |
| yuqing_cluster | name、keywords、heat、sample_count、window_start、window_end、trend |
| yuqing_propagation_node / yuqing_propagation_edge | 节点（账号/平台/影响力分/is_kol）、边（源、目标、传播量、时间） |
| alert_rule / alert_record / duty_roster | 规则区间与渠道、预警记录（等级、渠道、状态、silence_key、duty_user）、值班表 |
| dispatch_order | post_id、dept、assignee、status、remark、timeline |
| report_task | type、range_start、range_end、file_path、status、created_by |
| collect_task | file_name、total、success、failed、error_detail、status |

- 所有业务表预留 `ext_json`（JSON）扩展字段与 `created_at/updated_at/deleted_at` 软删除支持。

### 主要接口（/api/v1）

| 接口 | 说明 |
| --- | --- |
| POST /auth/login、POST /auth/refresh、GET /auth/me | 登录与身份 |
| GET/POST/PUT/DELETE /keywords/subjects、/keywords/negative-words、GET /keywords/stats | 关键词维护 |
| POST /posts/import、POST /posts/generate | 导入与造数 |
| GET /posts、GET /posts/{id}、PUT /posts/{id}/status、POST /posts/batch | 列表、详情、状态流转、批量操作 |
| GET /dashboard/overview、/dashboard/trend、/dashboard/emotion-index、/dashboard/hot-ranking | 看板数据 |
| GET /analysis/emotion/summary、POST /analysis/cluster/run、GET /clusters、GET /posts/{id}/propagation | 分析能力 |
| GET /search | 关键词 + 语义检索 |
| GET /alerts、PUT /alerts/{id}/ack、GET/PUT /alerts/rules、GET/PUT /alerts/duty | 预警中心 |
| POST /reports、GET /reports、GET /reports/{id}/download | 报表中心 |
| GET/POST/PUT/DELETE /system/users、/system/roles、/system/configs、GET /system/logs | 系统管理 |
| GET /ai/ask | 快捷问答（S1） |

## 6. 非功能需求

- 性能：列表接口 P95 < 500ms（10 万条数据量）；看板首屏 < 2s；语义搜索 < 1s。
- 安全：bcrypt 加盐存储密码；JWT 过期与刷新；RBAC 接口级鉴权；短信/SMTP 密钥掩码返回；操作日志全量落库；防 SQL 注入与 XSS。
- 兼容性：Chrome/Edge 最新版；1440/1024/768/375 自适应；手机端可查看预警与列表。
- 可维护性：统一异常处理与错误码、结构化日志（traceId 贯穿）、核心打分与关键词匹配逻辑有单元测试。
- 可靠性：采集与分析失败可重试并记录原因；LLM 降级不影响入库。

## 7. 验收标准

- AC-001：Given 管理员已登录，When 导入一份正负混合的 CSV，Then 仅「主体词+负面词」命中的记录入库，并返回成功/失败条数与错误明细。
- AC-002：Given 一条新入库舆情，When 情感分析完成，Then 详情页展示风险分、负面等级、情绪强度与负面摘要。
- AC-003：Given 一条风险分 85 的舆情，When 触发预警，Then 生成预警记录并通过配置渠道通知值班人，30 分钟内同事件不再报警。
- AC-004：Given 数据量 1 万条，When 分析员打开看板，Then 所有图表与概览卡片 2 秒内渲染完成。
- AC-005：Given 处置人收到派单，When 更新状态为已回复，Then 列表状态同步且操作日志记录操作人、时间与变更前后值。
- AC-006：Given 只读访客登录，When 访问系统管理或处置接口，Then 返回 403 且前端隐藏入口。
- AC-007：Given 一条误报舆情，When 标记误报，Then 该条不计入统计并进入反馈池。

## 8. 明确不做（Out of Scope）

- 不做真实全网爬虫与反爬突破，不接入微博/小红书官方付费 API（仅预留适配器接口）。
- 不实现真实电话外呼与短信网关对接（短信/电话为配置项 + 模拟发送 + 发送日志）。
- 不做多租户、跨组织隔离、计费与商业化能力。
- 不做移动原生 App（仅响应式 Web）。
- 不做深度学习模型训练与自研情感模型（规则 + 词典 + 可选 LLM）。
