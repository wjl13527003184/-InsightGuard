# yuqing-analysis-platform 规约（Spec）

- **版本**：v1.36
- **状态**：已生效
- **最后更新**：2026-10-28
- **来源**：原始需求「参考舆情监控系统-完整说明书，开发一个功能完善的舆情分析后台系统，数据库 127.0.0.1/root/123456/yuqingfenxi，包含采集接入、实时监控预警、情感分析、热点聚类、传播路径与影响力、趋势可视化、关键词与语义搜索、多维统计报表、用户权限与角色管理、操作日志与审计、系统配置与阈值、数据导出与报告生成；界面含数据看板、监控列表、分析详情、预警中心、报表中心、系统管理；响应式多终端；表结构预留扩展字段。」
- **过程产物**：结构化提示词见 `specs/_structured-prompt-draft.md`；三轮评审建议 R-01～R-27 已全部采纳。

## 1. 概述

本系统是一套本地可运行的舆情分析后台平台，面向校园/单位负面舆情值守场景。系统以「只让负面词入库」为核心策略（主体词与负面修饰词组合命中才触发入库），提供从采集接入、情感倾向分析、热点聚类、传播影响力分析，到分级预警、派单处置、归档复盘、报表导出的完整闭环，并配套用户角色权限、操作日志审计与系统阈值配置能力。技术上采用 FastAPI + MySQL 8 后端与 Vue3 + Element Plus 前端分离架构，规则打分为主、DeepSeek 大模型增强为辅并可自动降级，保证离线环境下核心链路可用。

## 2. 目标与非目标

**目标**

1. 管理员登录后可在 5 分钟内完成「看态势 → 定位事件 → 派单处置 → 导出报告」闭环。
2. 入库数据信噪比高：仅「主体词 + 负面词」命中的记录入库，误命中可控可调。
3. AI 能力隐形融入各环节（情感打分、负面摘要、聚类命名、传播图谱、快捷问答、误报反馈），且 LLM 不可用时核心链路不阻塞。
4. 全量操作可审计、全量配置可追溯、全量统计口径统一。
5. 响应式适配 PC / 平板 / 手机，PC 为主，移动端可查看预警与列表。

**非目标（本期不做）**

1. 不接入微博/小红书/抖音**官方付费 API**；**不做反爬突破**（签名破解、验证码识别、代理池、风控 SDK 逆向）。B站/贴吧/百度资讯按 v1.6 增量、微博按 v1.12 增量实现「公开可见搜索结果」低频采集适配器（微博使用登录态 Cookie 抓取登录后公开可见的搜索结果，凭据只存 `backend/.env`，失效即标记失败并告警），抓取失败时优雅降级不阻塞主链路；小红书/抖音不登记采集适配器行（实测其网页端数据需 `x-s`/`__ac_signature` 等签名，属本非目标禁止范围）。**v1.24**：不再保留任何「占位适配器」——未实现真实抓取的平台不进入采集管理，避免出现只能看不能跑的条目。**微信（v1.18）：只做「公众号文章」与「公众号账号」两类公开搜索结果采集；公众号账号不写 `yuqing_post` 而落信源表 `wechat_account`；视频号不做**——它没有公开 Web 检索入口，自建抓取需客户端协议逆向，属本非目标禁止范围。**v1.19 补充**：搜狗跳转链点击时会由前端 JS 追加 `k`/`h` 参数并跳反爬验证页，复现该逻辑属绕过反爬，**不做**，因此 `WECHAT_FETCH_DETAIL` 默认关闭、正文降级为搜索摘要。
2. 不实现真实电话外呼与短信网关对接（短信/电话为配置项 + 本地 mock 发送 + 发送日志落库）。
3. 不做多租户、跨组织隔离、计费与商业化能力。
4. 不做移动原生 App（仅响应式 Web）。
5. 不做深度学习模型训练与自研情感模型（规则 + 词典 + 可选 LLM + 本地 embedding）。

## 3. 用户与场景

| 角色 | 场景 | 期望结果 |
| --- | --- | --- |
| 超级管理员（super_admin） | 配置关键词/采集源/模型灵敏度/预警阈值/通知渠道，管理用户与角色，查看操作日志 | 系统按配置稳定运行，配置变更与操作全部可追溯 |
| 舆情分析员（analyst） | 日常查看看板与监控列表，执行情感与聚类分析、语义搜索，生成日报周报 | 快速定位爆发事件并产出可交付报告 |
| 处置/值班人员（operator） | 接收预警与派单，在「我的待办」处理工单（处理中/已回复/已忽略/误报），完成后归档 | 工单闭环，状态与时间线可查 |
| 只读访客（viewer） | 仅查看看板、监控列表与报表，不可处置、不可配置、不可导出原始明细 | 无越权入口，读取行为留痕 |

**环境与前提**

- 浏览器：Chrome/Edge 最新版；断点 1440 / 1024 / 768 / 375。
- 数据库：MySQL 8，`127.0.0.1:3306`，账号 `root`，密码 `123456`，库名 `yuqingfenxi`，字符集 `utf8mb4`。
- 时区：统一 `Asia/Shanghai`。
- 数据输入方式：Excel/CSV 批量导入、模拟数据生成器；真实采集仅留接口。
- LLM：环境变量存在 `DEEPSEEK_API_KEY` 时默认启用 AI 增强，缺失或调用失败时静默降级为规则模式，界面标注「AI 增强未启用」。

## 4. 功能需求

| 编号 | 需求描述 | 优先级 | 来源 |
| --- | --- | --- | --- |
| v1.32 | 2026-10-27 | **可视化 Cookie 管理（FR-006 增强，新增配置界面）**。触发：Cookie 只能写在 `backend/.env` 的单行长串里（`k1=v1; k2=v2`），非技术用户漏分号、贴错平台即整条采集失败。① **数据模型**：新增表 `collect_cookie`（`platform_code + name` 唯一，一行一个键值，含 `domain` / `path` / `expires_at` / `source`），值用 Fernet 加密落库（`enc:v1:`），迁移脚本 `scripts/migrate_cookie_store.py`（`--sync-env` 把 .env 的 Cookie 拆成键值导入，该平台库内已有数据则跳过、不覆盖人工维护内容；本次演示库导入 baidu 22 / weibo 14 / bilibili 27 条）。② **服务层** `cookie_store_service`：`parse_cookie_text` 支持三种输入——浏览器复制的 `a=1; b=2`、Chrome 导出的 JSON 数组、带 `Domain/Path/Expires/Secure` 属性的标准格式（属性自动归到上一条 cookie，不会当成三条新 cookie）；`cookie_header(platform)` 供采集与健康探针共用，**库优先、库空回落 .env**（升级前只写 .env 的部署无需迁移即可继续），带 30s 进程内缓存，写入后立即失效；`export_text` 默认输出掩码。③ **接口**：`GET/POST /collect/cookies`、`PUT/DELETE /collect/cookies/{id}`、`DELETE /collect/cookies`（按平台或全部清除）、`POST /collect/cookies/import`（merge 覆盖同名 / replace 先清空）、`GET /collect/cookies/export?includeValues=`；响应一律只回掩码与长度，编辑时值留空即「不修改」，审计只记平台与键名、绝不记值（NFR-008）。④ **采集侧统一**：`baidu_news` / `tieba` / `zhihu` / `weibo` / `bilibili` 五处 Cookie 读取改走 `cookie_header()`，`cookie_health_service` 的探针同源（页面「凭据健康」与「Cookie 库」不再各说各话）。⑤ **前端**：新增组件 `CookieManagerDialog.vue`（采集管理弹窗新增「Cookie 管理」入口）——平台标签页、键值表格（值掩码 + 字符数、域名缺省按平台提示、过期状态 有效/即将过期/已过期/会话级）、新增/编辑表单（名称带常见键候选、值不回显、域名/路径/过期时间可空）、批量导入（粘贴即解析 + 合并/覆盖）、导出（默认掩码、勾选真实值需二次确认）、按平台清除；库里为空但 .env 有值时页面明确提示「正在使用 .env 配置」。 | 用户需求（可视化 Cookie 管理界面） |
| v1.31 | 2026-10-27 | **登录会话自动续期 + 采集凭据健康探测（FR-001 / FR-006 增强，统计口径不变）**。触发：要求「Cookie 即将过期时自动续期、替换旧值、会话不中断」。**现状盘点**：后端 `/auth/refresh` 与前端 `authApi.refresh` 早已存在，但**前端从未调用**，access 到期即被踢回登录页——缺的只是续期链路。① **平台会话续期**：`request.ts` 增加 JWT `exp` 解析、`ensureFreshToken` 单飞续期（并发请求共享同一 Promise）、请求拦截器**临期预刷新**（阈值 `min(300s, TTL×10%)`，30s 兜底，短效令牌也能提前续）、响应拦截器对 `40102/40103` **续期后重放原请求一次**（`_retry` 防死循环，账号禁用 40104 不重试）；失败分两类降级——凭据失效（401/业务码）→ 清令牌 + 提示 + 回登录页并带 `redirect`，网络/5xx → **保留会话** + 30s 冷却 + 提示，后端恢复后自动接上；新增 `useTokenHeartbeat` 60s 心跳（`visibilitychange` 隐藏时暂停，覆盖「停在看板不动」）、多标签页 `storage` 同步；路由守卫进入受保护页前预续期，避免「刚好过期闪回登录页」；登录与续期同时落 `expiresAt` / `ttl`（前端判断临期用，不参与鉴权）。② 后端：`_token_payload` 增加 `refreshExpiresIn`（前端可提示「连续 N 天无操作需重新登录」）；`/auth/refresh` 增加独立 IP 滑动窗口限流 `REFRESH_RATE_LIMIT_PER_MINUTE`（默认 30/分钟，与登录计数分开，防止被当作令牌爆破入口）。③ **采集凭据健康（第三方 Cookie 只能探测、不能续期）**：新增表 `collect_credential_health` 与 `scripts/migrate_credential_health.py`；`cookie_health_service` 用**一次轻量请求**判定：baidu=搜索结果页（跳登录→expired / 安全验证→risk）、weibo=搜索页（432 或跳 passport→expired / 有 card-wrap→valid）、bilibili=`x/web-interface/nav` 的 `isLogin`；状态 `valid|expired|risk|unconfigured|unknown`，落库内容**不含 Cookie 值**（NFR-008）；后台线程启动延迟 `COOKIE_PROBE_DELAY_SECONDS`=90s 首跑、每 `COOKIE_PROBE_INTERVAL_MINUTES`=360 分钟一轮，**不阻塞请求链路**；新增 `GET /collect/credentials` 与 `POST /collect/credentials/probe`（权限 collect:task / collect:import，写操作记审计）；采集侧 `cookieExpired` 直接回写 expired（不等下一轮定时探测）；采集管理页新增「采集凭据」区块（红/黄/灰标签 + 原因 + 重新检测按钮）。④ **合规边界**：百度/微博/B站的登录态 Cookie 没有服务端续期接口，伪造登录态属非目标，故采集侧只做探测与告警，**不实现自动续期**。实测：百度 `valid`(2.3s)、微博 `expired`（现网 WEIBO_COOKIE 已失效，页面标红）、B站 `valid`(0.3s) | 用户需求（Cookie 自动续期机制） |
| v1.30 | 2026-10-27 | **知乎发现扩容：多发现源聚合（FR-006 强化，统计口径不变）**。触发：用户提供知乎登录态 Cookie 后追问「能搜到更多吗」。**实测结论（登录态无增益）**：带 `z_c0` 的完整 Cookie + 完整浏览器头访问 `www.zhihu.com/question/*` 与 `/search` 仍返回 **403（584B 兜底页，带不带 Cookie 一致）**，`m.zhihu.com/question/*` 返回 200 但是**人机验证页**——属请求指纹 / 出口 IP 级拦截，按非目标「不做反爬突破」**不绕过**，因此未新增 `ZHIHU_COOKIE` 配置（避免留下「配了也没用」的假功能）。改走扩容发现面：① 新增 `COLLECT_ZHIHU_SOURCES`（逗号分隔，默认 `m_baidu,pc_baidu`），`SOURCE_URLS` 统一登记入口，百度系按源附加 `BAIDU_COOKIE`、PC 端补 `Referer`，并补齐 `sec-ch-ua` / `sec-fetch-*` 常规浏览器头（只有 UA 时百度 PC 与搜狗会回壳页）；② `fetch_html` 新增 `trip_on_block` 与 `headers` 参数：多入口适配器传 `trip_on_block=False`，**单源被风控只跳过该源**（记 `blocked` 指标但不 trip 冷却），避免一个搜索引擎挂掉把整条链路拖停；③ `COLLECT_ZHIHU_QUERIES` 由 2 提到 4（结合主体词 × 负面探测词）；④ 解析抽出 `_collect`，多源结果按 questionId 合并去重；新增 `_UI_TEXT` 过滤被当成标题的页面文案（实测出现过「文章」「推荐您搜索」）；⑤ sogou 实测 200 但卡片正文在 `data-*` 属性里、拿不到发布时间（入库前会被丢弃），保留为可选源但默认不启用。实测增益（关键词「广东白云学院」，4 词 × 2 源 / 8 次请求 / 22.7s）：**12 个去重问题、10 条可解析发布时间**，对比修复前单源单查询 4~5 条；标题全部干净（无 CSS / JSON 噪声） | 用户追问（提供了知乎 Cookie，问能否搜到更多） |
| v1.29 | 2026-10-27 | **采集链路实测校准：贴吧风控熔断 + 知乎发现可用性修复（FR-006 强化，统计口径不变）**。实测结论：① 贴吧对本机出口 IP 全站返回 **403「百度安全验证」**（http/https、带不带 BDUSS 一致，curl 与裸 TLS 复核），requests 侧表现为 ReadTimeout，4 个查询词全部请求失败（`pages=0 / fetched=0 / retries=4`）；② 知乎在 `COLLECT_ZHIHU_ENABLED=false` 下直接跳过（`queries=0`），且即使开启，**不带 `BAIDU_COOKIE` 访问 m.baidu.com 只回 1.4KB 空壳页**（0 条链接），带 Cookie 才返回 1.8MB / 12 条 question 链接。修复：① `rate_limit.classify_response` 新增 `block_status` 参数并由 `BaseAdapter.fetch_html` 透传，贴吧声明 `{403}` → 归 `BLOCKED` **熔断进冷却**（此前按 `FATAL` 只跳过日志，下一轮继续撞同一堵墙）；② 贴吧适配器复用 `.env` 的 `BAIDU_COOKIE`，并新增「**连续 2 个查询词完全无响应即提前结束本轮**」短路（原先 4 词 × 2 次尝试 × 10s ≈ 80s 白等，且不再额外请求吧内列表）；③ 知乎适配器复用 `BAIDU_COOKIE`；④ 知乎发现改为「**链接锚点切卡片 + 先净化后提取**」：新增 `text_extract.strip_embedded_noise`（清理成对与**残缺** script/style 块，切片后 `</script>` 常不在片段内，旧正则失效导致内联 JS/CSS 漏成正文）、`_DATE_PREFIX` / `_DATE_FRAGMENT`（摘掉粘在片段首部的日期），从百度内联 CSS 与转义 JSON 里捞回标题与摘要——修复前标题是 `-height:var(--cos-leading-subtitle-sm)`、发布时间全空（入库前被 v1.16 口径丢光，最终入库 0 条），修复后实测 4/4 条标题干净、时间可解析、摘要可读；⑤ 知乎无发布时间条目新增聚合告警，排障时能区分「没抓到」与「抓到了但没有时间」；⑥ 同步修正 `test_adapter_multientry` 中 2 条 v1.27 遗留的过时断言（评论已独立为 `comments_text`，不再拼进正文） | 用户反馈（贴吧与知乎搜不到数据） |
| FR-001 | 用户可以使用账号密码登录，系统签发 JWT，并在每次请求校验账号 `status` 与 token 有效性；**v1.20 增量**：登录前须通过服务端生成的图形验证码（有效期、一次性、错误次数上限、按 IP 与账号双维度限流），验证码缺失/错误/过期时阻止登录并给出明确提示 | Must | 原始需求 M1；v1.20 增量 |
| FR-002 | 系统按角色控制菜单与接口访问（接口级 RBAC 鉴权），并支持一人多角色 | Must | 原始需求 M1 / 评审建议 R-13 |
| FR-003 | 用户可以上传 Excel/CSV 导入舆情数据，系统自动探测编码（UTF-8/GBK），校验必填列并返回逐行错误明细（行号 + 列名 + 原因） | Must | 原始需求 M2 / R-21 |
| FR-004 | 系统对导入文件设置大小与行数上限，超过阈值时返回可读提示并自动转为异步任务，用户可查询进度、成功/失败/剩余条数 | Must | 原始需求 M2 / R-10 |
| FR-005 | 用户可以一键生成模拟舆情数据（可指定条数、时间跨度、平台分布、正负比例），用于演示与测试 | Must | 原始需求 M2 |
| FR-006 | 系统提供可插拔采集适配器接口（`fetch() -> list[PostDTO]`）与定时调度；已实现 bilibili / tieba / baidu_news / weibo / wechat_mp 五类「公开搜索结果」低频采集（微博需配置登录态 Cookie，失效时任务标记 failed 并告警；微信按「通道 × 内容类型」两级扩展，`public_page` 通道实测覆盖公众号文章，账号解析能力保留待 `official` / `thirdparty` 通道，命中验证码即熔断并标记 failed），小红书/抖音/视频号仍不在范围内。**v1.23 增量（多入口 + 知乎）**：同一平台的不同入口共用 `platform_code`——B站评论区记 `bilibili`、贴吧吧内列表记 `tieba`、微博话题记 `weibo`，采集管理里仍是一条适配器，靠运行指标区分入口产出，避免重复抓取同一批列表；新增知乎适配器（`zhihu`，默认停用），因站内搜索需 `x-zse-96` 签名、未登录问答页返回 403，只做「搜索引擎 `site:zhihu.com` 发现 + 摘要降级」；黑猫投诉不接入（列表 JS 渲染、接口需私有参数，属逆向私有接口）。**v1.24 增量（占位清退 + 串行排期）**：采集管理只展示已实现真实抓取的 6 个适配器（`baidu_news` / `weibo` / `bilibili` / `tieba` / `zhihu` / `wechat_mp`）；`init_db` 不再预置占位行，`seed_social_adapters.py` 改为「登记 + 以 `register_all()` 为唯一口径软删未注册行 + 同步排期」；`cron_expr` 支持相位写法（`M * * * *` / `M-N/k * * * *`），到期判定由「距上次运行 ≥ 间隔」升级为「本槽位还没跑过」（`_cron_plan` / `_last_slot` / `_adapter_is_due`），巡检间隔常量化 `PATROL_MINUTES=5`；排期按「整点一轮、每 10 分钟一个槽位」串行错开——:00 百度资讯、:10 微博、:20 B站、:30 贴吧、:40 知乎（默认停用）、:50 微信公众号（默认停用），相位须为 5 分钟的整数倍，单轮 1~3 分钟 + `COLLECT_MAX_CONCURRENCY=1` 保证任一时刻只有一个平台在抓；排期唯一口径落在 `app/services/adapters/schedule.py` | Must | 原始需求 M2 / R-20；v1.12 / v1.18 / v1.19 / v1.23 / v1.24 增量 |
| FR-007 | 用户可以新增/编辑/删除主体词与负面触发词，启用/禁用关键词，并查看每个关键词的命中数量统计 | Must | 原始需求 M3 |
| FR-008 | 系统仅在「主体词 + 负面词」出现在同句或 30 字窗口内时触发入库；匹配采用 jieba 按词匹配而非子串匹配，并对「不/没/无/别/未」等否定前缀做 3 字内抑制，同时支持白名单 | Must | 原始需求 M3「只让负面词入库」/ R-16 / R-09 |
| FR-009 | 系统可以基于已入库语料自动推荐关联负面词（LLM 可用时用 LLM，不可用时退化为共现词频统计） | Should | 说明书 2.2.2 / R-27 |
| FR-010 | 用户可以配置情感分析灵敏度（高/中/低），其作用点为「疑似负面」判定阈值，不改写 FR-008 的入库触发规则 | Must | 说明书 2.4.1 / R-09 |
| FR-011 | 用户可以按时间范围、来源平台、负面等级、情绪强度、处置状态、风险分区间筛选舆情列表，并支持排序与游标分页。**v1.25 增量（筛选项收敛）**：「来源平台」筛选项与看板平台下拉只列「可能有数据」的平台——检索可达集合（6 个适配器直出 + 百度结果链接归一 + 导入兜底 `import`）∪ 库中已出现的 `platform_code`；`campus_wall`（校园墙）、`official`（官方渠道）无任何采集入口，不再出现在下拉中，历史/导入数据若确实用到仍会补回，避免「有数据却筛不到」；模拟造数的平台轮转表同步去掉 `campus_wall`，不再制造永远采不到的来源。**v1.26 修订（取代 v1.25 的「可采集白名单」）**：白名单靠人判断「哪些平台可能采到」，容易与实际状态脱节（小红书/抖音已无适配器却仍留标签）——改为**纯数据驱动**：`platforms` 只返回库中有效数据（未软删除）出现过的 `platform_code`，按数据量降序；零数据平台一律不出现，采到数据后自动出现。名称字典 `/dashboard/platforms` 恢复返回全量字典，仅用于「编码 → 中文名」解析，不再兼作下拉数据源 | Must | 原始需求 M4 / R-19；v1.25 / v1.26 增量 |
| FR-012 | 用户可以对单条或批量舆情执行派单、标记误报、忽略、导出；批量接口返回逐条成功/失败结果与原因 | Must | 原始需求 M4 / R-22 |
| FR-013 | 用户可以将舆情软删除并移入回收站，支持在回收站内恢复；软删除数据不参与任何统计与预警 | Must | 评审建议 R-15 / R-03 |
| FR-014 | 用户可以撤销误报标记，撤销后该条重新计入统计并恢复其处置状态 | Must | 评审建议 R-03 / R-15 |
| FR-015 | 系统对入库舆情输出情感极性（正/中/负）、情绪强度（愤怒/不满/失望/中性）、负面等级（轻微抱怨/明显投诉/重大危机）、风险分（0-100，clamp）与负面核心句摘要 | Must | 原始需求 M5 |
| FR-016 | 系统在 LLM 超时、限流、无 Key 或返回结构非法时自动降级为规则打分，并在分析结果中标注 `model_version`：LLM 复核成功时记录**实际调用的模型名**（如 `deepseek-flash`），降级为规则时标注 `rule-fallback`，未启用 LLM 时为 `rule`；详情页「分析模型」按此写明具体模型 | Must | 评审建议 R-07 / 用户反馈（模型标注不具体） |
| FR-017 | 用户可以将舆情标记为误报，误报数据进入反馈池、不计入统计，其已产生的预警记录被标记为「已撤回」 | Must | 说明书 2.3.2/2.4.4 / R-03 |
| FR-018 | 系统可以按时间窗执行热点话题聚类，生成话题簇（名称、关键词、热度值、样本数、趋势方向） | Must | 原始需求 M6 |
| FR-019 | 聚类以异步任务执行并返回 `task_id`，用户可轮询任务进度与结果，任务失败可重试 | Must | 原始需求 M6 / R-06 |
| FR-020 | 用户可以在分析详情页查看传播节点图谱、关键传播者（KOL）、平台分布与扩散趋势判定 | Must | 原始需求 M7 |
| FR-021 | 系统按固定算法生成传播图数据：平台与账号为节点，同作者跨平台提及为边；影响力分 = 0.5×likes + 0.3×comments + 0.2×shares 归一化；影响力分 ≥ P90 标记为 KOL | Must | 评审建议 R-18 |
| FR-022 | 分析详情页展示 AI 处置建议（LLM 不可用时输出基于等级与传播趋势的规则化建议模板） | Must | 说明书 2.3.3 / R-12 |
| FR-023 | 数据看板展示负面舆情趋势折线（近 7/30 天）、负面情绪指数仪表盘（含环比）、实时热度 Top5、概览卡片（今日新增/待处理/已处理/已忽略）、平台与等级分布图 | Must | 原始需求 M8 / R-27 |
| FR-024 | 数据看板展示最近负面舆情 Top5~10（标题、来源、时间、负面等级标签），点击可跳转详情页 | Must | 说明书 2.1.2 / R-27 |
| FR-025 | 看板与预警中心可按 30 秒间隔自动刷新（可选 SSE），口径为「数据入库后 5 分钟内可见」 | Must | 说明书 3 实时性 / R-20 |
| FR-026 | 用户可以按关键词检索舆情标题、正文、作者、平台，检索走 ngram 全文索引或自建倒排表 | Must | 原始需求 M9 / R-05 |
| FR-027 | 用户可以执行语义相似检索（本地 `bge-small-zh` 生成 512 维向量存 `VARBINARY`，≤5 万条用 numpy 暴力余弦），返回相似度排序结果与相似度分值 | Must | 原始需求 M9 / R-04 |
| FR-028 | 系统按左闭右开区间分级触发预警：`[50,70)` 站内信 + 邮件、`[70,90)` 短信、`[90,100]` 电话 + 短信 + 邮件，区间可由管理员配置 | Must | 原始需求 M10 / R-09 |
| FR-029 | 系统对同一事件在 30 分钟内只报警一次：`silence_key = sha1(主体词 + 归一化标题 + 平台簇)`，通过唯一索引 + `INSERT ... ON DUPLICATE KEY UPDATE` 原子去重；静默期内风险等级升高时允许补发一次 | Must | 原始需求 M10 防轰炸 / R-02 |
| FR-030 | 系统按值班表轮询确定通知对象，支持跨零点班次与无人值班兜底接收人 | Must | 说明书 2.4.2 / R-02 |
| FR-031 | 系统记录每次通知的渠道、目标、报文、状态、耗时与是否模拟，用户可查询发送记录并对失败项重试 | Must | 原始需求 M10 / R-08 / R-14 |
| FR-032 | 用户可以在预警中心确认预警、流转状态（待确认/已确认/已处理/已撤回）并查看关联舆情 | Must | 原始需求 M10 |
| FR-033 | 用户可以生成日报、周报与自定义区间报表 | Must | 原始需求 M11 |
| FR-034 | 报表支持按时间、平台、来源、负面等级、情绪强度、处置状态多维统计，含同比/环比 | Must | 原始需求 M11 |
| FR-035 | 用户可以导出报表为 Excel / CSV / PDF，PDF 使用注册的中文字体（`STSong-Light` 或内嵌 NotoSansSC） | Must | 原始需求 M11 / R-17 |
| FR-036 | 报表以异步任务生成，用户可查询任务状态、失败原因并重试，成功后下载 | Must | 原始需求 M11 / R-14 |
| FR-037 | 管理员可以配置情感分析灵敏度与分析模型（「速度优先 / 精度优先」热切换） | Must | 原始需求 M12 / 说明书 2.4.1 |
| FR-038 | 管理员可以配置短信网关与 SMTP 参数，密钥类字段在接口返回中一律掩码 | Must | 原始需求 M12 / R-26 |
| FR-039 | 管理员可以配置预警分级阈值、静默期时长与各项系统参数 | Must | 原始需求 M12 |
| FR-040 | 管理员可以管理用户与角色，角色×功能权限矩阵可配置且前端菜单按权限渲染 | Must | 原始需求 M12 / R-13 |
| FR-041 | 管理员可以按操作人/模块/动作/时间/结果筛选并导出操作日志；日志记录操作人、模块、动作、对象、变更前后值、IP、UA、耗时，敏感字段脱敏后落库 | Must | 原始需求 M12 / R-26 / R-27 |
| FR-042 | 管理员可以配置操作日志保留期，过期日志按策略清理 | Should | 评审建议 R-27 |
| FR-043 | 用户可以将舆情派单给部门与处置人，处置人可在「我的待办」查看看板并流转工单状态，全程记录时间线 | Must | 评审建议 R-01 |
| FR-044 | 用户可以将处置完成的舆情归档，归档中心只读展示，支持按时间与部门检索 | Must | 评审建议 R-12 |
| FR-045 | 用户可以查看事件复盘视图（事件时间线、处置耗时、通知渠道与效果评估） | Should | 评审建议 R-12 |
| FR-046 | 用户可以在看板使用快捷 AI 问答，支持「今日概况 / 本周热点 / 风险预警」模板与自由提问（LLM 不可用时返回规则化统计摘要） | Must | 说明书 2.1.3 / R-03 |
| FR-047 | 用户可以切换暗色主题与演示大屏模式 | Should | 评审建议 S3 |
| FR-048 | 系统可以通过站内消息中心向处置人推送预警，支持已读/未读 | Could | 评审建议 C2 |
| FR-049 | 系统可以将同一事件的跨平台舆情自动归并为同一事件（供静默期与聚类共用事件模型） | Must | 评审建议 R-02 / C1 |
| FR-050 | 系统对写操作支持幂等键去重，对配置类编辑使用乐观锁 `version`，冲突时返回可读提示 | Must | 评审建议 R-11 |
| FR-051 | 系统在无数据、无关键词、聚类样本不足、图谱无节点等场景返回结构化空态而非报错或空白页 | Must | 评审建议 R-23 |
| FR-052 | 管理员可以登记多个大模型配置（模型名称、模型类型、API 地址、API 密钥、温度 / 最大令牌数 / Top P / 超时等参数、启用状态），支持列表查看、新增、编辑、删除、启用 / 禁用与指定「当前使用」；配置持久化存储，API 密钥加密落库且接口只回显掩码 | Must | 本版新增（模型配置界面） |

| FR-053 | 内容审核覆盖**全部 UGC 文本入口**：标题、正文、评论三通道统一送审，命中结果必须记录所属字段与原文位置（`comments_text` 独立成列，不再拼进正文） | Must | 用户需求（内容审核场景） |
| FR-054 | 系统可识别**规避写法**：插分隔符（`曝 光`/`曝*光`）、全半角与零宽字符、繁体、插汉字（`曝个光`）、`synonym` 近义、`typo` 错字；命中后回写 `variantType = exact / normalized / inserted / synonym / typo`，纯规则、不依赖第三方分词/繁简库 | Must | 用户需求（内容审核场景） |
| FR-055 | 分级处理策略按「不同负面词权重和」判定：`pass`（低于复核阈值，正常入库并预警）/ `review`（≥复核阈值，入库但**挂起复核、不推送预警**）/ `block`（≥拦截阈值或安全类词叠加达标，入库但**冻结**：不计入统计、不推送预警、不进事件与倒排）；阈值可由 `sys_config` 覆盖，默认复核 1.8 / 拦截 3.6。**v1.28 修订**：规则达拦截线但语义复核判定非负面时（规则与语义冲突），降级为 `review` 交人工，既不自动冻结也不静默放行 | Must | 用户需求（内容审核场景） |
| FR-056 | 人工复核闭环：待复核队列（冻结优先）→ 确认放行（解除冻结并补发预警）/ 判为误报（标记误报、撤回预警），裁决结果回写审核流水，供「某词/某写法误杀率」统计与规则迭代 | Must | 用户需求（内容审核场景） |
| FR-057 | 审核日志（`moderation_log`）留痕：命中词、命中字段、写法类型、权重、风险分、规则指纹（`r{条数}-{哈希}`）、LLM 模型、耗时、复核结论；提供流水查询与统计（结论分布、待复核数、命中词 Top、写法分布），**与人工操作日志分工**：内容维度看审核流水，操作维度看 `sys_operation_log` | Must | 用户需求（内容审核场景） |

## 5. 数据模型

数据库：MySQL 8 / `yuqingfenxi` / `utf8mb4` / `InnoDB`。所有业务表统一包含 `created_at`、`updated_at`、`deleted_at`（软删除，NULL 表示有效）；业务主表另含 `ext_json JSON`（预留扩展）与 `version INT`（乐观锁）。

### 5.1 用户与权限

| 实体 | 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `sys_user` | id / username / password_hash / nickname / email / phone / dept / status / last_login_at / login_fail_count / locked_until | BIGINT / VARCHAR(64) / VARCHAR(128) / VARCHAR(64) / VARCHAR(128) / VARCHAR(32) / VARCHAR(64) / TINYINT / DATETIME / INT / DATETIME | username 唯一 | status：1 启用 0 禁用 |
| `sys_role` | id / code / name / description / is_builtin | BIGINT / VARCHAR(64) / VARCHAR(64) / VARCHAR(255) / TINYINT | code 唯一 | 内置四角色 |
| `sys_permission` | id / code / name / type / parent_id / route_path / menu_key / sort | BIGINT / VARCHAR(128) / VARCHAR(64) / VARCHAR(16) / BIGINT / VARCHAR(255) / VARCHAR(64) / INT | code 唯一 | type：menu/button/api |
| `sys_user_role` | user_id / role_id | BIGINT | 联合唯一 | 支持一人多角色 |
| `sys_role_permission` | role_id / permission_id | BIGINT | 联合唯一 | 角色×权限矩阵 |
| `sys_operation_log` | id / operator_id / operator_name / module / action / target_type / target_id / before_json / after_json / params_masked / ip / ua / result / error_msg / cost_ms / created_at | BIGINT / … / JSON / JSON / TEXT / VARCHAR(64) / VARCHAR(512) / TINYINT / VARCHAR(512) / INT / DATETIME | 索引 `(module, created_at)`、`(operator_id, created_at)` | 参数脱敏后落库，无 `deleted_at` |
| `sys_config` | id / config_key / config_value / value_type / group_name / is_secret / description | BIGINT / VARCHAR(128) / TEXT / VARCHAR(16) / VARCHAR(64) / TINYINT / VARCHAR(255) | config_key 唯一 | `is_secret=1` 的返回掩码 |
| `sys_dict` / `sys_dict_item` | 字典类型 / 项 | — | — | 处置状态、平台、等级等枚举 |
| `sys_message` | id / user_id / title / content / biz_type / biz_id / is_read / read_at | — | 索引 `(user_id, is_read)` | FR-048 站内消息 |
| `sys_model` | id / name / model_type / api_base / api_key / temperature / max_tokens / top_p / timeout_seconds / is_enabled / is_default / remark | BIGINT / VARCHAR(64) / VARCHAR(32) / VARCHAR(255) / VARCHAR(512) / DECIMAL(3,2) / INT / DECIMAL(3,2) / INT / TINYINT / TINYINT / VARCHAR(255) | 索引 `(is_enabled, is_default)`、`(model_type)` | FR-052 模型配置；`name` 逻辑唯一（软删除行不占用）；`api_key` 为 Fernet 加密串；同一时刻至多一行 `is_default=1` |

### 5.2 关键词与规则

| 实体 | 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `monitor_subject` | id / word / alias / category / is_enabled / hit_count / sense_level / last_hit_at | BIGINT / VARCHAR(128) / VARCHAR(255) / VARCHAR(64) / TINYINT / BIGINT / TINYINT / DATETIME | word 唯一 | 主体词；`sense_level` 继承全局灵敏度可覆盖 |
| `monitor_negative_word` | id / word / weight / category / is_enabled / hit_count / source | BIGINT / VARCHAR(64) / DECIMAL(4,2) / VARCHAR(64) / TINYINT / BIGINT / VARCHAR(16) | word 唯一 | `source`：manual / ai_recommend |
| `monitor_keyword_rule` | id / subject_id / negative_word_id / match_window / enable_negation / whitelist / min_weight / is_enabled | BIGINT / BIGINT / BIGINT / INT / TINYINT / TEXT / DECIMAL(4,2) / TINYINT | 索引 `(subject_id, negative_word_id)` | `match_window` 默认 30（字） |
| `monitor_whitelist` | id / phrase / reason | — | — | 否定/白名单短语 |

### 5.3 舆情主体

| 实体 | 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `yuqing_source` | id / name / code / type / weight / is_enabled | BIGINT / VARCHAR(64) / VARCHAR(32) / VARCHAR(32) / DECIMAL(4,2) / TINYINT | code 唯一 | 校园墙/微博/贴吧/小红书/官方/导入 |
| `yuqing_post` | id / event_id / title / content / author / author_id / platform_code / url / publish_time / collect_time / likes / comments / shares / subject_id / matched_rule_id / matched_words / source_type / content_type / collect_task_id / dedup_hash | BIGINT / VARCHAR(64) / VARCHAR(512) / TEXT / VARCHAR(128) / VARCHAR(128) / VARCHAR(32) / VARCHAR(512) / DATETIME / DATETIME / INT / INT / INT / BIGINT / BIGINT / VARCHAR(512) / VARCHAR(16) / VARCHAR(16) / BIGINT / CHAR(40) | 索引 `(deleted_at, publish_time)`、`(deleted_at, risk 关联)`、`dedup_hash` 唯一、FULLTEXT `ft_post(title, content) WITH PARSER ngram` | `dedup_hash` 防重复导入；`source_type`：import/generate/adapter；`content_type`：post/article/video（默认 post，v1.18）；`ext_json` 存阅读量/在看数等扩展字段 |
| `yuqing_post_term` | id / post_id / term / field / pos | BIGINT / BIGINT / VARCHAR(64) / VARCHAR(16) / INT | 索引 `(term, post_id)` | 自建倒排表（FR-026 备选/命中统计） |
| `yuqing_analysis` | id / post_id / polarity / polarity_score / emotion_level / negative_level / risk_score / risk_dimension_json / negative_summary / cluster_id / spread_trend / spread_score / event_id / embedding / embedding_model / dispatch_suggestion / model_version / analyzed_at / is_false_positive / false_positive_by / false_positive_at / is_archived | BIGINT / BIGINT / VARCHAR(8) / DECIMAL(5,2) / VARCHAR(16) / VARCHAR(16) / TINYINT / JSON / VARCHAR(512) / BIGINT / VARCHAR(16) / DECIMAL(5,2) / VARCHAR(64) / VARBINARY(4096) / VARCHAR(64) / TEXT / VARCHAR(32) / DATETIME / TINYINT / BIGINT / DATETIME / TINYINT | post_id 唯一、索引 `(risk_score DESC, analyzed_at DESC)`、`(cluster_id)`、`(is_false_positive, negative_level)` | `polarity`：pos/neu/neg；`model_version`：LLM 复核成功=实际模型名（如 `deepseek-flash`）/ `rule-fallback` / `rule`；`ext_json` 预留 |
| `yuqing_event` | id / name / subject_id / platform_count / post_count / first_seen_at / last_seen_at / peak_risk_score / status | BIGINT / VARCHAR(255) / BIGINT / INT / INT / DATETIME / DATETIME / TINYINT / VARCHAR(16) | 索引 `(subject_id, last_seen_at)` | FR-049 事件归并，静默期与聚类共用 |
| `yuqing_cluster` | id / event_id / name / keywords / heat / sample_count / window_start / window_end / trend / algorithm / run_task_id | BIGINT / VARCHAR(64) / VARCHAR(255) / VARCHAR(512) / DECIMAL(10,2) / INT / DATETIME / DATETIME / VARCHAR(16) / VARCHAR(32) / VARCHAR(64) | 索引 `(window_start, window_end)` | trend：up/flat/down |
| `yuqing_propagation_node` | id / event_id / post_id / node_type / node_key / node_name / platform_code / influence_score / is_kol / depth | BIGINT / VARCHAR(64) / BIGINT / VARCHAR(16) / VARCHAR(128) / VARCHAR(128) / VARCHAR(32) / DECIMAL(8,2) / TINYINT / INT | 索引 `(event_id)`、`(is_kol, influence_score DESC)` | node_type：platform/author |
| `yuqing_propagation_edge` | id / event_id / source_node_id / target_node_id / volume / edge_time | BIGINT / VARCHAR(64) / BIGINT / BIGINT / INT / DATETIME | 索引 `(event_id)` | 传播边 |
| `yuqing_false_positive_pool` | id / post_id / analysis_id / marked_by / marked_at / revoked_at / reason / feedback_used | — | 索引 `(feedback_used)` | FR-017 反馈池 |

### 5.4 预警、派单与归档

| 实体 | 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `alert_rule` | id / level / min_score / max_score / max_inclusive / channels / silence_minutes / is_enabled / upgrade_notify | BIGINT / VARCHAR(16) / TINYINT / TINYINT / TINYINT / VARCHAR(64) / INT / TINYINT / TINYINT | 索引 `(min_score, max_score)` | 区间左闭右开，最高档 `max_inclusive=1` |
| `alert_record` | id / post_id / event_id / silence_key / level / risk_score / channels / status / silent_until / duty_user_id / ack_by / ack_at / handled_at / revoke_reason | BIGINT / BIGINT / VARCHAR(64) / CHAR(40) / VARCHAR(16) / TINYINT / VARCHAR(64) / VARCHAR(16) / DATETIME / BIGINT / BIGINT / DATETIME / DATETIME / VARCHAR(255) | 唯一索引 `uk_silence (silence_key, level, silent_until)`、索引 `(status, created_at)` | status：pending/acking/acked/handled/revoked |
| `alert_send_log` | id / alert_id / channel / target / payload / status / error_msg / is_simulated / retry_count / cost_ms / created_at | BIGINT / BIGINT / VARCHAR(16) / VARCHAR(128) / TEXT / VARCHAR(16) / VARCHAR(512) / TINYINT / INT / INT / DATETIME | 索引 `(alert_id)`、`(status, created_at)` | FR-031 通道发送记录 |
| `duty_roster` | id / duty_date / weekday / start_time / end_time / user_id / phone / is_holiday / is_backup | BIGINT / DATE / TINYINT / TIME / TIME / BIGINT / VARCHAR(32) / TINYINT / TINYINT | 索引 `(duty_date, start_time)` | 跨零点班次支持 |
| `dispatch_order` | id / post_id / event_id / dept / assignee_id / assigner_id / status / priority / remark / dispatch_suggestion / accepted_at / replied_at / closed_at / archived_at | BIGINT / BIGINT / VARCHAR(64) / VARCHAR(64) / BIGINT / BIGINT / VARCHAR(16) / VARCHAR(16) / VARCHAR(512) / TEXT / DATETIME / DATETIME / DATETIME / DATETIME | 索引 `(assignee_id, status)`、`(dept, status)` | status：pending/accepted/processing/replied/ignored/closed/archived/false_positive |
| `dispatch_timeline` | id / order_id / action / from_status / to_status / operator_id / remark / created_at | BIGINT / BIGINT / VARCHAR(32) / VARCHAR(16) / VARCHAR(16) / BIGINT / VARCHAR(512) / DATETIME | 索引 `(order_id, created_at)` | FR-043 时间线，复盘依据 |

### 5.5 任务、报表与统计

| 实体 | 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `collect_task` | id / type / file_name / file_path / total / success / failed / processed / status / error_detail / idempotent_key / started_at / finished_at | BIGINT / VARCHAR(16) / VARCHAR(255) / VARCHAR(512) / INT / INT / INT / INT / VARCHAR(16) / JSON / VARCHAR(64) / DATETIME / DATETIME | `idempotent_key` 唯一、索引 `(status, created_at)` | type：import/generate/adapter；status：queued/running/success/failed/partial |
| `report_task` | id / type / range_start / range_end / dimensions / dim_filter / file_format / file_path / file_size / status / error_msg / created_by / finished_at | BIGINT / VARCHAR(16) / DATETIME / DATETIME / VARCHAR(255) / JSON / VARCHAR(16) / VARCHAR(512) / BIGINT / VARCHAR(16) / VARCHAR(512) / BIGINT / DATETIME | 索引 `(status, created_at)`、`(created_by, created_at)` | FR-036 报表异步任务 |
| `analysis_task` | id / type / params_json / status / progress / result_ref / error_msg / started_at / finished_at | BIGINT / VARCHAR(16) / JSON / VARCHAR(16) / TINYINT / VARCHAR(255) / VARCHAR(512) / DATETIME / DATETIME | 索引 `(type, status)` | clustering / embedding / kpi |
| `yuqing_stat_daily` | id / stat_date / platform_code / subject_id / negative_level / emotion_level / new_count / pending_count / handled_count / ignored_count / false_positive_count / avg_risk_score / event_count | BIGINT / DATE / VARCHAR(32) / BIGINT / VARCHAR(16) / VARCHAR(16) / INT / INT / INT / INT / INT / DECIMAL(5,2) / INT | 唯一索引 `uk_stat (stat_date, platform_code, subject_id, negative_level, emotion_level)` | FR-023/FR-034 预聚合表，APScheduler 每 5 分钟物化 |
| `collect_adapter` | id / name / code / adapter_class / params_json / cron_expr / is_enabled / last_run_at / last_status | BIGINT / VARCHAR(64) / VARCHAR(32) / VARCHAR(128) / JSON / VARCHAR(64) / TINYINT / DATETIME / VARCHAR(16) | code 唯一 | FR-006 采集适配器登记与调度；`last_status` 取 queued/running/success/partial/failed/skipped，凭据失效写 failed。**v1.24**：只登记代码里真实注册的适配器（`register_all()`），不预置占位行；`cron_expr` 支持相位写法并在巡检窗口内按槽位判到期 |
| `wechat_account` | id / biz / name / alias / description / principal / source_keyword / last_article_at / is_enabled | BIGINT / VARCHAR(128) / VARCHAR(128) / VARCHAR(128) / TEXT / VARCHAR(128) / VARCHAR(128) / DATETIME / TINYINT | `biz` 唯一 | v1.18 公众号信源清单（**非舆情条目**）：由搜一搜发现，供后续按账号定向采集；搜索页拿不到 `__biz` 时用 `name:<账号名>` 占位。**v1.19 实测**：公开页账号搜索入口恒为空（央视新闻 / 人民日报 同样返回「暂无相关的官方认证订阅号」），故当前数据来源为 0，表结构保留给 `official` / `thirdparty` 通道 |

## 6. 接口契约

统一前缀 `/api/v1`；统一响应体 `{code, message, data, traceId}`；统一分页 `{page, pageSize, total, items}` 或游标 `{cursor, hasMore, items}`；写接口支持 `Idempotency-Key` 请求头，配置类更新需传 `version`。

**分页参数约定（v1.36 收敛，取代零散的 `Query(...)` 手写）**：`page` 默认 1 且 ≥1；`pageSize` 默认 20、上限 **200**（唯一的例外是 `GET /ai/messages` 上限 100——消息列表刻意更小，避免一次拉爆前端）。新增列表接口一律按此约定实现；`app/core/response.py::PageParams` 作为参考实现，改造存量接口时逐步接入，不做一次性批量替换（收益不足以覆盖 19 个接口的回归风险）。

**响应契约（v1.36）**：关键列表接口通过 `responses={200: {"model": ...}}` 声明响应结构（`app/schemas/`），`/openapi.json` 因此具备真实类型；`python scripts/export_openapi.py` 导出 `docs/openapi.json` 作为前端类型生成的输入。现阶段不启用 `response_model` 强校验（会过滤未声明字段），字段收敛后再逐个切换。

| 接口 | 输入 | 输出 | 异常 |
| --- | --- | --- | --- |
| `GET /auth/captcha` | username（可选，用于同账号维度限流） | enabled, captchaId, image（PNG data URI）, expiresIn, maxAttempts | 429 验证码获取过于频繁；`CAPTCHA_ENABLED=false` 时返回 `enabled=false` |
| `POST /auth/login` | username, password, captchaId, captchaCode（后两项 v1.20 新增，开启验证码时必填） | accessToken, refreshToken, user, roles, permissions | 400 验证码缺失(40004)/错误或已失效(40005)/过期(40006)；401 账号或密码错误；403 账号禁用；423 账号锁定；429 登录过于频繁 |
| `POST /auth/refresh` | refreshToken | 新 accessToken | 401 refresh 过期/失效 |
| `GET /auth/me` | — | 用户信息 + 菜单树 + 权限码列表 | 401 未登录/账号已禁用 |
| `GET/POST/PUT/DELETE /keywords/subjects` | word, alias, category, senseLevel, isEnabled, version | 主体词对象 | 409 word 重复；409 乐观锁冲突；409 已被规则引用不可删 |
| `GET/POST/PUT/DELETE /keywords/negative-words` | word, weight, category, isEnabled | 负面词对象 | 409 word 重复；409 乐观锁冲突 |
| `POST /keywords/recommend` | subjectId, topN | 推荐负面词列表（含来源 manual/ai_recommend） | 200 降级返回词频统计结果 |
| `GET /keywords/stats` | 时间范围, subjectId | 命中统计（词 × 命中数 × 趋势） | 参数非法 400 |
| `POST /posts/import` | multipart file, fieldMapping, dryRun | taskId, total, success, failed, errorDetail[]（`dryRun=true` 仅校验不入库） | 413 文件超限；415 格式不支持；400 缺必填列/编码无法识别 |
| `GET /collect/tasks` / `GET /collect/tasks/{id}` | status, type, 时间 | 任务列表 / 进度（processed/total、成功失败数） | 404 任务不存在 |
| `GET /collect/tasks/{id}/errors` | format=csv | 行级错误明细文件 | 404 无错误明细 |
| `POST /posts/generate` | count, daySpan, platformRatio, negativeRatio, subjectId | taskId | 400 参数越界 |
| `GET /posts` | 时间范围, platform, negativeLevel, emotionLevel, dispatchStatus, riskMin/riskMax, subjectId, keyword, cursor, pageSize, sort | 分页列表（含分析结果摘要） | 400 时间范围非法；400 riskMin>riskMax |
| `GET /posts/{id}` | — | 完整舆情 + 分析 + 事件 + 派单 + 预警 | 404 不存在或已删除 |
| `PUT /posts/{id}/status` | status, remark, version | 更新后的舆情 | 409 状态流转非法；409 乐观锁冲突 |
| `POST /posts/batch` | action(dispatch/ignore/export/delete/restore/revoke-false-positive), ids[], payload | `{successIds[], failedItems[{id, reason}]}` | 400 ids 为空或超过 500 条；403 无权限 |
| `DELETE /posts/{id}` / `POST /posts/{id}/restore` | — | 操作结果 | 404；409 已删除/未删除 |
| `PUT /posts/{id}/false-positive` / `DELETE /posts/{id}/false-positive` | reason | 标记/撤销结果 | 409 重复标记；404 无标记 |
| `GET /dashboard/overview` | 时间范围 | 概览卡片（今日新增/待处理/已处理/已忽略/环比） | 200 空数据返回 0 值 |
| `GET /dashboard/trend` | days=7\|30, platform, subjectId | 趋势序列（日期 × 数量 × 等级分层） | 400 days 非法 |
| `GET /dashboard/emotion-index` | date | 情绪指数、负面占比、环比 | 200 无数据返回空态结构 |
| `GET /dashboard/hot-ranking` | topN=5 | 快速发酵事件 Top N | 200 空数组 |
| `GET /dashboard/recent-posts` | limit=5~10 | 最近负面舆情列表 | 400 limit 越界 |
| `GET /analysis/emotion/summary` | 时间范围, groupBy | 情感分布、情绪强度分布、等级分布 | 400 groupBy 非法 |
| `POST /analysis/cluster/run` | windowStart, windowEnd, algorithm, minSample | 202 + taskId | 409 已有运行中任务；400 minSample 越界 |
| `GET /analysis/tasks/{id}` | — | 任务状态与进度 | 404 |
| `GET /clusters` | 时间窗, subjectId, minHeat | 话题簇列表 | 200 空数组 |
| `GET /clusters/{id}` | — | 簇详情 + 代表样本 | 404 |
| `GET /posts/{id}/propagation` | depth, minInfluence | 节点 + 边 + KOL 列表 + 平台分布 + 扩散趋势 | 200 无节点返回空态；404 舆情不存在 |
| `POST /posts/{id}/embedding` | — | 生成结果（embedding_model 标注） | 503 模型不可用 |
| `GET /search` | q, mode=keyword\|semantic, 过滤条件, topK | 结果列表（关键词模式含高亮；语义模式含相似度分） | 400 q 为空或超长；503 向量模型不可用（语义模式降级提示） |
| `GET /ai/ask` | question, template | answer, references[], modelVersion（LLM 成功为实际模型名，否则 `rule` / `rule-fallback`） | 200 LLM 不可用时返回规则化统计摘要 |
| `GET /alerts` | level, status, 时间, dutyUserId | 预警分页列表 | 400 参数非法 |
| `PUT /alerts/{id}/ack` | remark | 更新后的预警 | 409 状态非法；403 非值班人 |
| `GET /alerts/{id}/notifications` | — | 各渠道发送记录（含 is_simulated） | 404 |
| `POST /alerts/{id}/notifications/retry` | channel | 重试结果 | 409 静默期内；503 通道不可用 |
| `GET/PUT /alerts/rules` | level, minScore, maxScore, channels, silenceMinutes | 规则列表 / 更新结果 | 400 区间重叠或非连续；409 乐观锁冲突 |
| `GET/PUT /alerts/duty` | date, userId, startTime, endTime, isBackup | 值班表 / 更新结果 | 400 时间区间非法 |
| `POST /dispatch-orders` | postIds[], dept, assigneeId, priority, remark | 创建的工单 + 逐条结果 | 400 处置人为空；403 无权限 |
| `GET /dispatch-orders` | assigneeId, dept, status, 时间 | 工单分页（处置人「我的待办」入口） | 403 只能查看本人或管辖部门 |
| `PUT /dispatch-orders/{id}/status` | status, remark, version | 更新后的工单 | 409 状态流转非法；409 乐观锁冲突 |
| `GET /dispatch-orders/{id}/timeline` | — | 时间线列表 | 404 |
| `POST /dispatch-orders/{id}/archive` | — | 归档结果 | 409 未回复不可归档 |
| `GET /archives` | 时间, dept, subjectId | 归档列表（只读） | 403 无权限 |
| `GET /reviews/{eventId}` | — | 复盘视图（时间线、耗时、渠道效果） | 200 数据不足返回空态 |
| `POST /reports` | type, rangeStart, rangeEnd, dimensions[], dimFilter, fileFormat | 202 + taskId | 400 区间非法或跨度过大 |
| `GET /reports` / `GET /reports/{id}` | type, status, createdBy | 任务列表 / 状态与失败原因 | 404 |
| `GET /reports/{id}/download` | — | 文件流 | 409 未生成完成；410 文件已过期 |
| `GET /search`（导出）→ `POST /posts/export` | 同 GET /posts 过滤条件, fileFormat | 202 + taskId | 413 结果集超限 |
| `GET/POST/PUT/DELETE /system/users` | username, nickname, roles[], status, dept, version | 用户对象 | 409 username 重复；409 乐观锁冲突；409 不可删除自身/最后一名超管 |
| `GET/POST/PUT/DELETE /system/roles` | code, name, permissions[] | 角色对象 | 409 code 重复；409 内置角色不可删 |
| `GET /system/permissions` | — | 权限码与菜单树 | 403 |
| `GET/PUT /system/configs` | group, key, value, version | 配置项（`is_secret` 值掩码） | 409 乐观锁冲突；400 值类型非法 |
| `GET /system/models` | keyword, modelType, isEnabled | 模型配置数组（`apiKey` 掩码、`hasApiKey` 标记） | 403 |
| `GET /system/models/types` | — | 模型类型字典（value / label / defaultApiBase） | 403 |
| `POST /system/models` | name, modelType, apiBase, apiKey, temperature, maxTokens, topP, timeoutSeconds, isEnabled, isDefault, remark | 模型对象 | 409 name 重复；400 参数越界 / 地址非 http(s) / 类型非法；403 |
| `PUT /system/models/{id}` | 同上 + version | 模型对象 | 409 乐观锁冲突；404 不存在；`apiKey` 留空或为掩码时保持原密钥 |
| `PUT /system/models/{id}/status` | isEnabled | 模型对象 | 404；禁用当前项后自动切换到其它启用项 |
| `PUT /system/models/{id}/default` | — | 模型对象 | 400 未启用不可设为当前；404 |
| `DELETE /system/models/{id}` | — | `{id}` | 404；软删除并让出「当前使用」 |
| `GET /system/logs` | module, operatorId, action, result, 时间, page | 日志分页 | 403 |
| `GET /system/logs/export` | 同筛选条件 | 文件流 | 403；413 超限 |
| `GET /dashboard/stream`（可选 SSE） | — | 事件流（预警/新增计数） | 客户端不支持时前端回退 30s 轮询 |

## 7. 非功能需求

| 编号 | 类别 | 要求 | 验证方式 |
| --- | --- | --- | --- |
| NFR-001 | 性能 | 舆情列表接口 P95 < 500ms（数据量 10 万条、含多条件筛选） | 压测脚本 + 慢查询日志 |
| NFR-002 | 性能 | 看板首屏（全部图表 + 卡片 + 最近列表）2 秒内渲染完成 | 前端性能打点 + Lighthouse |
| NFR-003 | 性能 | 关键词检索 P95 < 500ms；语义检索 P95 < 1s（5 万条向量内） | 压测脚本 |
| NFR-004 | 性能 | 导入 10 万行 CSV 走异步任务且服务不阻塞，任务进度可查询 | 集成测试 |
| NFR-005 | 性能 | 大结果集导出使用流式写出，进程内存峰值 < 500MB | 内存监控 |
| NFR-006 | 安全 | 密码 bcrypt 加盐存储；JWT 有效期 access 2h / refresh 7d；连续 5 次失败锁定 15 分钟 | 单元测试 + 接口测试 |
| NFR-007 | 安全 | 接口级 RBAC 鉴权，越权返回 403；前端按权限码渲染菜单与按钮 | 接口测试（AC-006） |
| NFR-008 | 安全 | 密钥类配置（短信、SMTP）在接口返回与日志中一律掩码；手机号、邮箱、密码等字段统一脱敏 | 代码审查 + 接口测试 |
| NFR-009 | 安全 | 防 SQL 注入（ORM 参数化）、防 XSS（前端渲染转义 + 后端清洗）、导入文件类型与内容校验 | 渗透用例 |
| NFR-010 | 兼容性 | Chrome/Edge 最新版正常；1440/1024/768/375 四断点无横向滚动与内容溢出 | 多分辨率截图比对 |
| NFR-011 | 可用性 | 移动端可完成预警查看与状态确认、列表检索与详情浏览 | 手工验收 |
| NFR-012 | 可靠性 | LLM 超时（10s）/限流/无 Key/返回非法时降级规则打分，入库链路不受影响 | 断网与 Mock 故障注入测试 |
| NFR-013 | 可靠性 | 导入/聚类/报表任务失败可重试且不产生半量脏数据（事务或状态标记保证） | 故障注入测试 |
| NFR-014 | 可靠性 | 数据库不可用或慢查询时接口返回统一错误码而非 500 堆栈 | 接口测试 |
| NFR-015 | 可维护性 | 分层架构 api → services → repositories → models；统一异常处理与错误码表 | 代码审查 |
| NFR-016 | 可维护性 | 结构化日志（JSON）贯穿 traceId，请求入参出参可关联 | 日志抽样核对 |
| NFR-017 | 可维护性 | 核心逻辑（关键词匹配、风险打分、静默期去重、阈值分级）单元测试覆盖率 ≥ 80% | pytest 覆盖率报告 |
| NFR-018 | 可维护性 | 数据库变更由 Alembic 迁移管理，附带初始化种子数据脚本 | 迁移回滚演练 |
| NFR-019 | 时区一致性 | 全系统统一 `Asia/Shanghai`；统计区间左闭右开 | 边界用例 |
| NFR-020 | 吞吐 | 单机支持 200 并发查询，错误率 < 1% | 压测脚本 |
| NFR-021 | 安全 | 登录图形验证码由服务端生成与校验，答案不出接口；有效期默认 120s、校验通过即一次性作废、单张错误次数达上限作废；获取接口按 IP（10 次/分钟）与账号（6 次/分钟）双维度限流 | 接口测试 + 代码审查 |

## 8. 边界与异常

| 编号 | 场景 | 期望行为 | 来源 |
| --- | --- | --- | --- |
| EDGE-001 | 导入文件超过大小/行数上限（默认 ≤20MB / ≤10 万行） | 413 并提示「文件超过上限，请拆分后重传」，不创建任务 | 评审建议 C-1 |
| EDGE-002 | Excel 缺少必填列 | 整体拒绝，返回缺失列名清单，不写入任何数据 | 评审建议 C-2 |
| EDGE-003 | 文件编码为 GBK 或无法识别 | 自动尝试 UTF-8/GBK 探测；均失败则拒绝并提示编码不支持 | 评审建议 C-2 |
| EDGE-004 | 字段超长（title > 512、author > 128）或 URL/时间格式非法 | 该行失败并记入 `error_detail`（行号 + 列名 + 原因），其余行正常入库，任务状态置 `partial` | 评审建议 C-2 |
| EDGE-005 | 导入任务中途中断 | 任务置 `failed` 并记录已处理数量，可重跑；重跑按 `dedup_hash` 幂等不产生重复数据 | 评审建议 C-7 |
| EDGE-006 | 重复点击导入或生成报表（同一 `Idempotency-Key`） | 返回同一 taskId，不重复创建任务与数据 | 评审建议 C-5 |
| EDGE-007 | 两人同时编辑同一关键词/阈值配置 | 后提交者收到 409「配置已被他人修改，请刷新后重试」，不静默覆盖 | 评审建议 C-5 |
| EDGE-008 | 批量操作部分记录状态不满足 | 返回逐条结果 `{successIds, failedItems[]}`，前端展示失败明细，不做整体回滚 | 评审建议 C-6 |
| EDGE-009 | 风险分正好为 50 / 70 / 90 | 按左闭右开命中唯一档位（50→站内信+邮件，70→短信，90→电话+短信+邮件），不重复通知 | 评审建议 C-3 |
| EDGE-010 | 风险分小于 0 或大于 100 | 入库前 clamp 到 [0,100] 并记录告警日志 | 评审建议 C-3 |
| EDGE-011 | 同一事件 29:59 与 30:01 各触发一次 | 29:59 正常发送；30:01 视为静默期外，正常发送（区间左闭右开） | 评审建议 C-4 |
| EDGE-012 | 同一事件并发触发两次预警 | 唯一索引 + 原子 upsert 保证仅一条记录发送成功，另一条返回「静默期内已报警」 | 评审建议 C-4 |
| EDGE-013 | 静默期内风险等级升高（如 60 → 92） | 允许补发一次更高级别通知，并更新 `alert_record.level` | 评审建议 C-4 / FR-029 |
| EDGE-014 | 当日无值班人 | 通知兜底接收人（`is_backup=1` 或超级管理员），并在发送记录中标注兜底 | 评审建议 R-02 |
| EDGE-015 | DeepSeek 超时（>10s）/429/无 API Key/返回非 JSON | 降级规则打分，`model_version='rule-fallback'`（LLM 成功时则记录实际模型名），入库不阻塞，前端显示「AI 增强未启用」 | 评审建议 B-4 / C-7 |
| EDGE-016 | 库中 0 条舆情 | 看板卡片显示 0，图表显示空态占位文案，接口返回空数组而非报错 | 评审建议 C-8 |
| EDGE-017 | 未维护任何关键词即导入数据 | 全部记录记为「未命中」不入库，返回提示「请先配置主体词与负面词」 | 评审建议 C-8 |
| EDGE-018 | 聚类样本低于最小阈值（默认 10 条） | 不生成簇，任务返回「样本不足」提示而非空簇 | 评审建议 C-8 |
| EDGE-019 | 传播图谱无节点 | 详情页显示空态「暂无传播数据」，不报错 | 评审建议 C-8 |
| EDGE-020 | 语义检索时 embedding 模型不可用 | 自动回落零依赖哈希向量（`hashing-bigram-v1`）并在界面标注降级说明，不阻断检索 | 评审建议 R-04 / v1.1 修订 |
| EDGE-021 | 跨天/跨月/跨时区统计 | 统一 `Asia/Shanghai`，按 `publish_time` 聚合，报表与看板口径一致 | 评审建议 C-9 |
| EDGE-022 | 账号被禁用/删除后仍持有效 JWT | 每次请求校验 `status`，返回 401 并引导重新登录 | 评审建议 C-10 |
| EDGE-023 | 密码连续错误 5 次 | 锁定 15 分钟并返回 423；登录成功重置计数 | 评审建议 C-10 |
| EDGE-024 | refresh token 过期 | 返回 401，前端清理本地凭证并跳转登录页 | 评审建议 C-10 |
| EDGE-025 | 操作日志记录含密码/手机号/密钥的请求参数 | 按字段黑名单脱敏后落库，任何日志与接口响应均无明文 | 评审建议 C-11 |
| EDGE-026 | 已软删除的舆情 | 不参与任何统计、看板、预警与检索；仅回收站可见并可恢复 | 评审建议 C-12 |
| EDGE-027 | 已触发预警的舆情被标记误报 | 该条不计入统计，其 `alert_record.status` 置 `revoked` 并记录撤销原因，进入反馈池 | 评审建议 C-12 |
| EDGE-028 | 关键词被现网规则引用时删除 | 返回 409 并提示引用关系，需先解除引用 | 评审建议 R-15 |
| EDGE-029 | 搜索关键词为空或超长（>100 字） | 400 并提示长度要求，不执行全表扫描 | 评审建议 R-05 |
| EDGE-030 | 报表区间跨度过大（>1 年）或 `rangeStart >= rangeEnd` | 400 并提示区间约束 | 评审建议 R-14 |
| EDGE-031 | 导出结果集超过上限（默认 20 万行） | 拒绝并提示收窄筛选条件后重试 | 评审建议 B-10 |
| EDGE-032 | 报表文件已过保留期被清理 | 410 并提示重新生成 | 评审建议 R-14 |
| EDGE-033 | 处置人尝试查看非本人且非本部门的工单 | 403 并记录越权审计日志 | 评审建议 R-13 |
| EDGE-034 | 登录请求缺失验证码 / 验证码为空 | 400（40004）并提示「请输入验证码」，不校验账号密码、不累加登录失败次数 | v1.20 新增 |
| EDGE-035 | 同一个 `captchaId` 二次提交（已校验通过） | 400（40005）并提示「验证码已失效，请重新获取」，登录不通过（一次性使用） | v1.20 新增 |
| EDGE-036 | 验证码超过有效期（默认 120 秒） | 400（40006）并提示「验证码已过期，请重新获取」；前端到期自动换一张 | v1.20 新增 |
| EDGE-037 | 同一 IP 或同一账号短时间内高频请求验证码 | 429（42901）并提示获取过于频繁；已发放的验证码仍可正常完成一次登录 | v1.20 新增 |

## 9. 验收标准

- **AC-001**（对应 FR-003/FR-008/FR-026）：Given 管理员已登录且已配置主体词「深大食堂」与负面词「难吃」，When 上传一份含正负混合内容的 CSV（含正例「深大食堂很好吃」与负例「深大食堂难吃」），Then 仅负例入库，接口返回成功/失败条数与行级错误明细，且「不难吃」等否定表达不入库。
- **AC-002**（对应 FR-015/FR-016）：Given 一条新入库舆情，When 分析流程完成，Then 详情页展示风险分、负面等级、情绪强度、负面摘要与「分析模型」；LLM 复核成功时「分析模型」显示实际模型名（如 `deepseek-flash`），当 LLM 不可用时 `model_version` 为 `rule-fallback`（界面显示「规则引擎（LLM 降级回落）」）且仍返回完整结果。
- **AC-003**（对应 FR-028～FR-031/EDGE-009/EDGE-012）：Given 一条风险分 85 的舆情，When 触发预警，Then 生成 1 条 `alert_record`（等级为短信档）与对应 `alert_send_log`（标注 `is_simulated`）；同事件 30 分钟内再次触发不再新增记录；风险分 90 的舆情按最高档同时产生电话、短信、邮件三条发送记录。
- **AC-004**（对应 FR-023/NFR-001/NFR-002）：Given 库中已有 1 万条舆情，When 分析员打开数据看板，Then 全部图表、概览卡片与最近舆情列表在 2 秒内渲染完成，列表接口 P95 < 500ms。
- **AC-005**（对应 FR-041/FR-043）：Given 处置人收到派单，When 将工单状态更新为「已回复」并归档，Then 监控列表状态同步、`dispatch_timeline` 新增记录，`sys_operation_log` 记录操作人、时间与变更前后值。
- **AC-006**（对应 FR-002/NFR-007/EDGE-033）：Given 只读访客登录，When 访问系统管理、派单或状态流转接口，Then 返回 403；前端不渲染上述入口。
- **AC-007**（对应 FR-017/FR-014/EDGE-027）：Given 一条已触发预警的舆情，When 标记误报，Then 该条不参与看板与报表统计、其预警记录 `status='revoked'`、进入反馈池；撤销误报后统计恢复。
- **AC-008**（对应 FR-003/EDGE-001/EDGE-004/NFR-004）：Given 一份 10 万行 CSV，When 上传，Then 系统转为异步任务且在导入过程中其他接口正常可用；任务完成后可查询成功/失败/剩余条数并下载行级错误明细。
- **AC-009**（对应 FR-018/FR-019/EDGE-018）：Given 一个时间窗内有 50 条舆情，When 执行聚类任务，Then 返回 `task_id`，轮询到完成后得到话题簇列表（名称、关键词、热度、样本数、趋势）；样本不足时返回「样本不足」提示。
- **AC-010**（对应 FR-020/FR-021）：Given 一条已有传播数据的舆情，When 打开分析详情页，Then 图谱渲染节点与边、标注 KOL 与平台分布，并给出扩散趋势判定。
- **AC-011**（对应 FR-026/FR-027/NFR-003）：Given 库中 5 万条舆情，When 使用关键词检索与语义检索，Then 关键词检索 P95 < 500ms 且命中高亮，语义检索返回按相似度排序的结果且 P95 < 1s。
- **AC-012**（对应 FR-033～FR-036/NFR-005）：Given 分析员选择近 7 天区间，When 生成周报并选择 PDF，Then 任务异步完成、PDF 中文无乱码、包含时间/平台/等级/情绪/处置多维统计，且可下载。
- **AC-013**（对应 FR-038/FR-039/FR-041/NFR-008）：Given 管理员配置了短信与 SMTP 密钥，When 查询配置接口与操作日志，Then 密钥字段为掩码，日志中无明文密钥与手机号。
- **AC-014**（对应 FR-051/EDGE-016～EDGE-019）：Given 数据库为空且未配置关键词，When 打开看板与导入数据，Then 看板展示空态占位而非报错，导入返回「请先配置关键词」的明确提示。
- **AC-015**（对应 FR-046）：Given 管理员在看板输入「今日深大食堂的负面舆情主要集中在哪几个方面」，When 提交，Then 返回结构化回答与引用舆情列表；LLM 不可用时返回基于统计的规则化摘要而非报错。
- **AC-016**（对应 FR-001/NFR-021/EDGE-034～EDGE-037）：Given 用户打开登录页，When 未填验证码直接提交，Then 返回 400 且错误码 40004 并提示「请输入验证码」；填入正确验证码后登录成功，同一 `captchaId` 再次提交返回 40005；强制过期后提交返回 40006；同一 IP 或账号 1 分钟内超额获取验证码返回 429。

## 10. 实现任务拆解（供 vibe coding）

1. [ ] **T-01 工程骨架与规范**（依赖：无）：后端 FastAPI 分层目录（api/services/repositories/models/schemas/core）、统一响应体与异常处理、traceId 中间件、结构化日志、Alembic 配置；前端 Vite + Vue3 + TS + Element Plus + Pinia + Router 骨架与 Axios 拦截器。
2. [ ] **T-02 数据库建模与初始化**（依赖：T-01）：按第 5 章创建全部表、索引（含 ngram FULLTEXT、唯一索引、组合索引）、外键约束；编写初始化脚本与种子数据（4 角色、权限树、默认预警规则、平台字典、示例关键词）。
3. [ ] **T-03 认证与 RBAC**（依赖：T-02）：登录/刷新/登出、JWT 签发与校验、账号状态与锁定策略、权限码校验依赖、`/auth/me` 菜单树与权限码、登录限流与审计。
4. [ ] **T-04 系统管理模块**（依赖：T-03）：用户/角色/权限 CRUD、角色×权限矩阵、系统配置（含密钥掩码）、操作日志查询与导出、Alembic 迁移执行。
5. [ ] **T-05 关键词与规则管理**（依赖：T-02）：主体词/负面词/白名单 CRUD 与命中统计、灵敏度配置、AI 推荐负面词（含词频降级）、乐观锁与引用校验。
6. [ ] **T-06 匹配与打分引擎**（依赖：T-05）：jieba 分词、同句/30 字窗口命中、否定抑制、白名单过滤、规则风险打分与等级映射、阈值 clamp；单元测试覆盖 ≥80%。
7. [ ] **T-07 采集接入与导入任务**（依赖：T-02/T-06）：Excel/CSV 解析（编码探测、字段映射、逐行校验）、大小与行数上限、异步任务与进度查询、行级错误明细导出、模拟数据生成器、采集适配器接口与调度占位。
8. [ ] **T-08 情感分析与 LLM 降级层**（依赖：T-06）：DeepSeek 接入（timeout/重试/熔断/结构化输出校验）、负面摘要、AI 处置建议、`model_version` 标注、自动探测与手动开关。
9. [ ] **T-09 舆情监控列表与处置**（依赖：T-07/T-08）：多条件筛选与游标分页、列表与详情接口、状态流转、批量操作与逐条结果、软删除与回收站、误报标记与撤销、误报反馈池。
10. [ ] **T-10 事件归并与静默期**（依赖：T-09）：事件指纹生成、跨平台归并、`silence_key` 唯一索引原子去重、静默期升级补发、并发竞态测试。
11. [ ] **T-11 预警中心**（依赖：T-10/T-04）：分级规则配置（左闭右开校验）、通道适配器（站内信/邮件/短信/电话，含 mock 与 `alert_send_log`）、值班表与兜底、预警确认与状态流转、发送记录查询与重试。
12. [ ] **T-12 派单、归档与复盘**（依赖：T-09）：派单接口与「我的待办」、工单状态机与时间线、归档中心（只读约束）、复盘视图（时间线/耗时/渠道效果）。
13. [ ] **T-13 参数优化与向量化**（依赖：T-08）：本地 `bge-small-zh` 向量生成、`embedding` 写入、numpy 余弦检索接口、倒排表写入与命中统计、关键词检索接口（ngram 或倒排）、空态与降级处理。
14. [ ] **T-14 热点聚类**（依赖：T-13）：TF-IDF + MiniBatchKMeans 聚类任务（202 + task_id + 进度）、簇命名（LLM 优先/关键词降级）、热度与趋势计算、最小样本阈值。
15. [ ] **T-15 传播图谱分析**（依赖：T-10/T-14）：节点与边生成算法、影响力分与 KOL 判定（P90）、平台分布与扩散趋势、图谱查询接口。
16. [ ] **T-16 数据看板**（依赖：T-09/T-15）：预聚合表 `yuqing_stat_daily` 与 APScheduler 每 5 分钟物化、TTL 缓存、概览/趋势/情绪指数/热度榜/最近列表接口、前端 ECharts 按需引入与四断点响应式布局。
17. [ ] **T-17 报表中心与导出**（依赖：T-16）：日报/周报/自定义区间任务、多维统计与同环比、Excel（write_only 流式）/CSV/PDF（注册中文字体）导出、文件保留期与失败重试。
18. [ ] **T-18 快捷 AI 问答与消息中心**（依赖：T-16）：问答接口与模板、引用舆情、规则化降级摘要、站内消息推送与已读未读。
19. [ ] **T-19 前端页面装配与联调**（依赖：T-03～T-18）：数据看板、监控列表、分析详情、预警中心、报表中心、系统管理六大模块页面、权限渲染、暗色主题与大屏模式、30s 轮询刷新。
20. [ ] **T-20 交付验证**（依赖：T-19）：AC-001～AC-015 逐条验证、边界用例（EDGE-001～EDGE-033）用例化、并发与故障注入测试、10 万条压测、多分辨率截图比对、一键启动脚本与 README。
21. [x] **T-21 登录图形验证码**（依赖：T-03，v1.20）：服务端 PNG 生成与内存存储（有效期 / 一次性 / 错误次数上限）、`GET /auth/captcha` 与 `POST /auth/login` 校验接入、IP 与账号双维度限流、前端登录页验证码输入与图片刷新（含移动端布局）、`tests/test_captcha.py` 用例（AC-016 / EDGE-034～EDGE-037）。
22. [x] **T-22 采集安全加固与相关性提升**（依赖：T-06 / T-16，v1.21）：频控统一（令牌桶抖动 / 单轮配额 / 指数退避 / 风控页识别）、命中风控熔断 + 冷却、采集专用串行池与随机错峰、运行指标（`collect_adapter.last_metrics_json` + 接口 `lastMetrics` + 前端展示）、库驱动搜索词（主体词别名 × 负面词）与采集侧粗筛、`tests/test_collect_safety.py` 单测。
23. [x] **T-23 详情页正文补全**（依赖：T-22，v1.22）：`text_extract.html_to_article_text` 通用正文提取、`BaseAdapter.detail_budget` / `enrich_posts` 默认关闭、B站官方 view 接口（av/BV）、百度结果链接正文、贴吧首楼提取、`RunMetrics.enriched` 与接口透传、`tests/test_detail_enrich.py` 单测；代理池与浏览器 stealth 明确列为非目标。
24. [x] **T-24 多入口采集扩展**（依赖：T-22 / T-23，v1.23）：B站评论区（官方 wbi 评论接口，并入正文）、贴吧吧内列表（`f?kw=` 主题列表 + 最后回复时间近似）、微博话题（`#主体词#` 查询置顶）、知乎适配器（搜索引擎发现 + 摘要降级，默认停用）、`fetch_html(block_reason=...)` 定制风控提示、`seed_social_adapters.py` 登记与字典补齐、`tests/test_adapter_multientry.py` 单测；黑猫投诉因需逆向私有接口不接入。
25. [x] **T-25 占位适配器清退与串行排期**（依赖：T-22 / T-24，v1.24）：`init_db.py` 移除占位预置、`seed_social_adapters.py` 改为「登记 + 按 `register_all()` 软删未注册行 + 同步排期」、新增 `app/services/adapters/schedule.py` 作为 cron 唯一口径、`collect_service` 相位式到期判定与 `PATROL_MINUTES` 常量化、前端「占位」改为「未注册」红标 + 可读调度周期、`tests/test_adapter_schedule.py` 单测 15 项；演示库已执行，采集管理 10 行 → 6 行（清退 `xhs_adapter` / `campus_import`）。
26. [x] **T-26 内容审核机制**（依赖：T-25，v1.27）：`text_norm` 归一化与变体识别、`monitor_negative_word_alias` 别名表（28 条）、三通道分字段审核与 `FieldHit` 定位、`moderation_service` 五档结论（pass/review/block + 安全类 + LLM 降级）、`moderation_log` 审核流水、`/moderation/*` 四个接口与 `moderation:log`、`moderation:review` 权限、`migrate_moderation.py` 幂等迁移、前端「内容审核」页（待复核/流水/统计）、`test_text_norm.py` + `test_moderation.py`；有效数据口径扩展为「∧ 非冻结」。
27. [x] **T-27 采集链路实测校准**（依赖：T-22 / T-24，v1.29）：`classify_response(block_status=...)` 站点级拒绝码熔断 + `fetch_html` 透传、贴吧复用 `BAIDU_COOKIE` 与「连续无响应」短路、知乎复用 `BAIDU_COOKIE`、`text_extract.strip_embedded_noise` 残缺块清理、知乎「链接锚点卡片 + 摘要补捞 + 日期前缀清理」解析、无发布时间聚合告警；`test_collect_safety` / `test_adapter_multientry` / `test_detail_enrich` 新增 6 项用例。
28. [x] **T-28 知乎多发现源聚合**（依赖：T-24 / T-27，v1.30）：`COLLECT_ZHIHU_SOURCES` 与 `SOURCE_URLS` 多入口登记、`fetch_html(trip_on_block=/headers=)` 单源隔离熔断、查询数 2→4、`_collect` 多源合并去重、`_UI_TEXT` 页面文案过滤；`test_adapter_multientry` 新增多源合并去重 / 单源风控不熔断 / 未知源回落 3 项用例。
29. [x] **T-29 登录会话自动续期**（依赖：T-02，v1.31）：`request.ts` 的 `exp` 解析 / `ensureFreshToken` 单飞 / 临期预刷新 / 401 重放 / 双类降级 / `handleSessionExpired` 统一出口、`useTokenHeartbeat` 心跳与多标签同步、路由守卫预续期、`_token_payload.refreshExpiresIn`、`/auth/refresh` 限流；`test_api_flow` 新增续期返回轮换令牌、access 当 refresh 被拒、伪造 refresh 被拒、凭据接口不泄露 Cookie 4 项用例。
30. [x] **T-30 采集凭据健康探测**（依赖：T-22 / T-25，v1.31）：`collect_credential_health` 表与迁移脚本、`cookie_health_service`（百度/微博/B站三探针 + 五态口径 + 后台线程 + 采集回写）、`GET/POST /collect/credentials*`、采集管理页「采集凭据」区块；`tests/test_cookie_health.py` 11 项纯逻辑用例。
31. [x] **T-31 可视化 Cookie 管理**（依赖：T-22 / T-30，v1.32）：`collect_cookie` 表与 `migrate_cookie_store.py --sync-env`、`cookie_store_service`（三格式解析 / 掩码 / header 缓存 / .env 回落 / 导入导出）、6 个 `/collect/cookies*` 接口、五个适配器与健康探针统一读取、前端 `CookieManagerDialog.vue` 与采集管理入口；`tests/test_cookie_store.py` 纯逻辑 8 项 + 接口 3 项（含写入后自清理）。
32. [x] **T-32 测试库隔离与采集异步化**（依赖：T-02 / T-22，v1.33）：`tests/conftest.py` 切换 `<DB_NAME>_test` 并复用 `init_db.init_schema_and_seed()` 建表播种（含「库名必须含 test 且不等于业务库」硬校验）、`test_cookie_export_masks_by_default` 自建数据去环境依赖、`POST /collect/adapters/{code}/run` 改为登记任务 + 投递采集池并返回 `taskId`、`collect_task` 新增 `skipped` 终态与 `fetched/cookieExpired/metrics` 字段、前端改轮询 `GET /collect/tasks/{id}`；`tests/test_collect_manual_run.py` 3 项（异步投递 / 未注册拒绝 / 上轮未结束跳过）+ 收尾不覆盖 partial。
33. [x] **T-33 路由与权限基座加固**（依赖：T-03，v1.34）：`api/v1/router.py` 显式注册 13 个路由模块（漏挂=启动失败）、`tests/test_router_mount.py`（模块清单 + 子路由齐全）、`core/deps.py` 权限码 60s 缓存与显式失效（角色权限/用户角色/删用户）、`tests/test_permission_cache.py`；前端 `usePagedList` 请求序号、keep-alive key 改 `route.name`、`request.ts` 错误提示附 traceId。
34. [x] **T-34 任务可靠性、门禁与仓库整理**（依赖：T-12/T-16，v1.34）：`tasks/scheduler.py` 的 `run_job()` 统一执行壳（超时/有限重试/运行态）+ `TASK_JOB_TIMEOUT_SECONDS` / `TASK_JOB_MAX_RETRY` + `job_status()` 暴露 lastStatus/lastError/costMs、`tests/test_job_runner.py`；前端 ESLint + Vitest + `npm run lint/test`、`scripts/ci.sh` 统一门禁；交付物与遗留教学脚本移入 `docs/`、README 目录树同步。
35. [x] **T-35 Alembic 迁移基线**（依赖：T-02，v1.35）：`backend/alembic.ini`（ASCII）+ `alembic/env.py`（URL 取自 settings、导入 app.models）+ `alembic/script.py.mako` + `versions/0001_baseline.py`（create_all checkfirst / downgrade 不 drop）；`alembic stamp` 与 `alembic upgrade head` 双路径写入 README；`alembic check` 作为漂移自检（测试库实测 `No new upgrade operations detected.`）。
36. [x] **T-36 共享状态与接口契约**（依赖：T-03/T-09，v1.36）：`core/state.py`（StateStore 接口 + 内存/Redis 双实现 + 降级告警）、`captcha_service` 迁到状态层、启动多 worker 自检、`/system/status` 暴露后端；`app/schemas/` + `responses` 声明 + `scripts/export_openapi.py` + `docs/openapi.json`。
37. [x] **T-37 前端收敛**（依赖：T-19，v1.36）：`config/icons.ts` 图标白名单与 `resolveIcon`（element chunk −129 kB）、`CollectManagerDialog.vue` 拆出（`MonitorListView` 889→646 行）、`FilterBar.vue` 统一筛选栏（归档中心 / 操作日志）。
38. [x] **T-38 契约与分页约定入规**（依赖：T-36，v1.36）：第 6 章补「分页参数约定（pageSize ≤200，`/ai/messages` 例外）」「响应契约声明方式与 `docs/openapi.json` 用途」「为何暂不启用 `response_model`」。

## 11. 变更日志

| 版本 | 日期 | 变更内容 | 触发来源 |
| --- | --- | --- | --- |
| v1.36 | 2026-10-28 | **横向扩展与前端收敛（承接体检报告第 3 批遗留项）**。① **共享状态抽象（RISK-001）**：新增 `app/core/state.py`——`StateStore` 窄接口（`get/set/pop/ttl/window_hit/count_prefix`）+ `MemoryStateStore`（默认，单机零依赖）+ `RedisStateStore`（`REDIS_URL` 配置且安装了 `redis` 时启用，连接失败自动降级并告警）；`captcha_service` 从模块字典迁到该接口（一次性语义由 `pop` 保证，「已过期 40006」靠 value 内的 `expire_at` + 60s 存储宽限期区分，行为与改造前一致）；启动自检 `_check_state_store_backend()` 在多 worker + 内存后端时明确告警；`/system/status` 新增 `stateStore: {backend, multiInstanceReady, hint}`。新增 `tests/test_state_store.py` 7 项。**明确边界**：采集侧 token bucket / 配额 / 冷却仍在 `adapters/rate_limit.py`（采集是单进程串行设计），不强行统一。② **接口契约（RISK-006 前半）**：新增 `app/schemas/`（`ApiEnvelope` / `PageData` / `CursorData` / `PostListItem`），`GET /posts`、`GET /posts/recycle` 通过 `responses={200: {"model": ...}}` 声明响应结构 —— 只影响 OpenAPI，不启用 `response_model` 强校验（避免过滤未声明字段）；新增 `scripts/export_openapi.py` 导出 `docs/openapi.json`（125 paths / 43 schemas）作为前端类型生成输入；新增 `tests/test_openapi_contract.py` 4 项锁定契约。③ **前端图标按需（RISK-009 前半）**：新增 `src/config/icons.ts` 白名单（50 个实际用到的图标）+ `resolveIcon()`（开发态对未登记图标告警），`main.ts` 不再 `import * as` 整包注册；`element` chunk **1090.17 kB → 960.72 kB**（gzip −34.6 kB）。**注意**：菜单/路由 meta/`StatCard` 均用字符串图标名 + `<component :is>`，不能直接删全局注册，必须走白名单。④ **巨型组件拆分（RISK-007）**：采集管理（适配器排期 + 立即采集 + 凭据健康）抽为 `components/CollectManagerDialog.vue`，`MonitorListView.vue` **909 → 646 行**，主页面只保留列表 / 处置 / 导入 / 造数；`LoginView.vue` 的 632 行 scoped 样式外置为 `login-view.css`（`<style scoped src>`，作用域仍生效，构建产物 `LoginView-*.css` 9.61 kB），组件行数 **941 → 308 行**。⑤ **筛选栏收敛（RISK-013 第一步）**：新增 `components/FilterBar.vue`（字段 schema → 输入/下拉/时间范围 + 查询/重置），`ArchiveView` 与 `system/LogView` 改用它，各减少约 13~14 行重复模板与一份重复的筛选结构。⑥ **分页与契约约定写入第 6 章**（RISK-005 决策：`pageSize` 上限统一 200、仅 `/ai/messages` 为 100；`PageParams` 保留为参考实现，存量接口不做一次性批量替换）。⑦ **验证**：`ruff check` 全通过；`pytest` 全量 304 项通过（新增 14 项）；`npm run type-check`、`npm run test`（3 项）、`npm run build` 全通过。⑧ **未完成项及原因**：`RISK-010`（ECharts 6 升级）属 breaking change，无浏览器视觉回归手段，本轮不做；`RISK-006` 的「前端 TS 类型生成」需 openapi-typescript，本机 npm 镜像包文件缺失无法安装；`RISK-009` 的「组件级按需引入」需 unplugin-vue-components，同受 npm 阻塞 | 项目体检报告（第 3 批遗留项） |
| v1.35 | 2026-10-28 | **数据库变更版本化（NFR-018 落地）**。此前 `requirements.txt` 声明了 `alembic==1.14.0` 但仓库无 `alembic.ini`/`versions/`，实际靠 `init_db.py` 全量 `create_all()` + 17 个手写 `migrate_*` 脚本演进，现网与代码的 schema 漂移（缺列/缺索引/ngram 索引未建）只能在运行期以 500 或慢查询暴露。本次①新增 `backend/alembic.ini`（**纯 ASCII**：Windows 下 configparser 按 GBK 读取，中文注释会直接启动失败）、`alembic/env.py`（连接串从 `settings.database_url` 读取并转义 `%`，导入 `app.models` 注册元数据，`compare_type=True`）、`alembic/script.py.mako`；②新增基线 revision `0001_baseline`：`upgrade()` 按当前模型 `create_all(checkfirst=True)`（已有库不重建），`downgrade()` 明确不 drop 业务表；③固化两条路径——全新环境 `init_db.py` 建表后 `alembic stamp 0001_baseline`，已有库升级 `alembic upgrade head`；④**漂移自检**：提交前 `python -m alembic check`，输出 `No new upgrade operations detected.` 才算模型与库一致（已在 `yuqingfenxi_test` 实测通过）；⑤此后任何表结构改动必须新增 revision，不再手写 `migrate_*.py`；⑥附注：本机 Python 环境此前并未安装 alembic（仅写在 requirements 里），说明「依赖清单声明 ≠ 环境实际可用」，与体检报告的 DEP-005 结论一致 | 项目体检报告（ERR-004） |
| v1.34 | 2026-10-28 | **工程基座加固（可维护性/可靠性，不改业务需求与验收标准）**。承接项目体检报告第 2、3 批。① **路由显式注册（NFR-015 可维护性）**：`api/v1/router.py` 由 `importlib` 动态挂载改为 13 个模块显式 import + `include_router`，模块改名/循环导入从「warning 后静默 404」变为启动即失败；新增 `tests/test_router_mount.py` 断言模块清单与「全部子路由已挂载」。② **权限码缓存（NFR-001 性能）**：`core/deps.py` 增 `PERMISSION_CACHE_TTL_SECONDS=60` 与 `invalidate_permission_cache()`，普通用户按 `user_id` 缓存，超管共用一份「全量权限码」缓存（保持 `/auth/me` 契约不变）；角色权限矩阵变更、用户角色/状态变更、删除用户均显式失效；新增 `tests/test_permission_cache.py` 3 项。③ **定时任务可靠性（NFR-004 可靠性）**：`tasks/scheduler.py` 增 `run_job()` 统一执行壳——单次超时（`TASK_JOB_TIMEOUT_SECONDS`，各 job 可覆盖）、异常有限重试（`TASK_JOB_MAX_RETRY`，超时不重试）、运行态记录（`status/lastError/costMs`）并通过 `job_status()` 暴露；解决 `max_instances=1` 下一个卡住的 job 永久停摆且无告警；新增 `tests/test_job_runner.py` 3 项。④ **前端请求体验**：`usePagedList` 增请求序号（先发后到的响应丢弃，修「筛选没生效」竞态）；`DefaultLayout` keep-alive key 由 `fullPath` 改 `route.name`；`api/request.ts` 增 `withTrace()`，业务码/403/4xx/5xx 提示统一附「追踪码」，对齐后端 `traceId`。⑤ **前端质量门禁**：新增 `eslint.config.mjs`（ESLint 9 flat config，TS 语义交给 vue-tsc）、`vitest.config.ts`、`src/composables/usePagedList.spec.ts`（3 项）、`npm run lint/test` 脚本；新增 `scripts/ci.sh` 作为本地与任意 CI 的统一门禁（ruff + pytest + npm ci + lint + type-check + test + build）。⑥ **仓库结构**：交付物（说明书 PDF / PPT / 流程图 / 口述稿）与早期 LangGraph 教学脚本统一移入 `docs/`（后者在 `docs/legacy-langgraph/`），根目录只留代码、规约、启动脚本与检查报告；README 目录树与参考路径同步。⑦ **验证**：`ruff check` 全通过；`pytest` 全量通过（约 290 项）；`npm run type-check` 通过；`npm run test` 3 项通过。**已知环境阻塞**：本机 npm 镜像存在包文件缺失（`eslint` 内部模块、`esutils` 版本不可用），`npm run lint` 需在干净环境/CI 执行，代码侧配置已就绪 | 项目体检报告（批次 2 / 批次 3） |
| v1.33 | 2026-10-28 | **测试库隔离 + 手动采集异步化（NFR-004 / NFR-018 相关工程约束，不含新功能）**。触发于项目体检（`project-check-report.md`）两项 P0。① **测试库隔离（TEST-001 闭环）**：`tests/conftest.py` 此前复用业务库，跑一次用例就在演示库写入报表任务/报表文件/舆情，断言还隐式依赖历史数据（如「导出必有掩码」依赖库里已有 baidu Cookie）。改为在导入 `app.main` **之前**把 `settings.DB_NAME` 切到 `<DB_NAME>_test`（可用 `TEST_DB_NAME` 覆盖），并加硬校验「库名含 test 且不等于业务库」，否则直接中止；会话级夹具复用 `scripts/init_db.py` 新增的 `init_schema_and_seed(drop=True)` 建库建表写种子——测试库权限树/角色/关键词与真实种子同源，避免漂移；`test_cookie_export_masks_by_default` 改为自建 Cookie 并在 finally 清理，去掉环境依赖。全量 284 项用例在测试库通过，业务库零写入。② **手动采集改异步（NFR-004）**：`POST /collect/adapters/{code}/run` 此前在请求内同步跑完「抓取 + 详情补全 + LLM 复核 + 入库」，单次可达数十秒（前端 axios 超时被迫放到 120s），反代 30~60s 超时后前端显示失败而后台仍在写库。现在只做「校验 + 登记 `collect_task`（`status=queued`）+ 投递采集串行池」，立即返回 `{started, async, taskId, status:'queued'}`；抓取仍由 `run_adapter_task` 执行（保留 last_run_at / last_status 回写语义），进度与结果通过既有 `GET /collect/tasks/{id}` 轮询。③ **任务口径细化**：`collect_task` 对适配器任务新增 `skipped` 终态；`task_to_dict` 增补 `fetched` / `cookieExpired` / `metrics`（取自 `ext_json`）；收尾函数 `_finalize_run_task` 只补 `finished_at`，不覆盖入库阶段已写的 `partial`（避免部分成功被判成功）。④ **前端**：`MonitorListView.runAdapterNow` 改为「提交 → 每 2s 轮询（上限 10 分钟）→ 按终态给出成功/跳过/失败/凭据失效/风控提示」，不再长占连接。⑤ **静态检查**：`ruff check . --fix` 清零 4 项（3×I001 / 1×F401）。⑥ **验证**：`ruff check` 全通过、`compileall` 通过、`npm run type-check` 通过、`pytest` 全量通过（独立测试库）。⑦ 附注：v1.29–v1.32 的变更内容此前只体现在第 10 章任务表（T-29～T-31），本节未逐条补记，历史内容未删除 | 项目体检报告（P0：ERR-001 测试直连业务库 / ERR-002 采集同步阻塞） |
| v1.28 | 2026-10-26 | **公告/宣传类语境误判修复 + 存量语义复核补跑（FR-054/FR-055 细化）**。问题：列表里「最豪华宿舍曝光啦」「招聘公告（举报或投诉电话）」「考点指南」「抢先看…环境曝光」等**明显非负面**内容被判为「轻微抱怨 23/27 分」，且判定结果列显示「未知」，让人以为判定失效。根因两条：① 「曝光」「投诉」是语境依赖词，褒义/公告语境照样命中；② 这些条目 `model_version = rule`——批量入库的 LLM 额度（默认 5 条/任务）用完后就只剩关键词分，没有语义复核兜底；③ 「未知」其实是**传播趋势**（赞/评/转不足时无法算走势），与情绪/负面判定无关，UI 文案有误导。修复：① 白名单新增 8 条特异短语（`曝光啦`/`抢先看`/`举报或投诉`/`投诉电话`/`考点指南`/`招聘公告`/`应急预案`/`处理预案`），按既有「整句命中即豁免」机制生效；② 新增 `scripts/seed_whitelist.py` 同步白名单（只补不删，幂等）；③ 新增 `scripts/rerun_analysis.py` 给 `rule`/`rule-fallback` 的存量补跑 LLM 语义复核，演示库 17 条补跑后 **16 条翻转为非负面**（风险分压到 ≤20，列表显示「非负面」标签）；④ `post_service.reanalyze` 补上 `comments_text` 入参（v1.27 遗漏，重算时评论通道风险会被漏掉）；⑤ **规则与语义冲突处置**：权重达拦截线但语义判定非负面时降为 `review`（交人工），修正「非负面却冻结」的自相矛盾状态，`test_moderation` 对应用例同步；⑥ `rerun_moderation.py` 增加「解冻后补写倒排」与解冻计数（冻结时清过倒排，解冻不补会导致搜索结果永久缺失）；⑦ 前端 `RiskTags` 给传播趋势加 tooltip，明确「未知 = 互动量不足，与情绪/负面判定无关」。演示库重审终态：46 条 → pass 41 / review 4 / block 1（valid 44），白名单命中 3 条、语义复核翻转 16 条 | 用户反馈（这些判成负面/未知，实际非负面） |
| v1.27 | 2026-10-26 | **内容审核机制（FR-053 ~ FR-057，新增审核域）**。需求来源：内容审核场景要求「负面词高准确率识别与拦截 + 覆盖文本/标题/评论 + 分级处置（标记/拦截/复核）+ 近义变体规避识别 + 审核日志留痕」。① **审核范围**：`yuqing_post` 新增 `comments_text`，B 站评论不再拼进 `content`（此前评论里的风险只能算作正文风险，无法分字段定位）；`matcher.match(title, content, comments)` 三通道拼审并回填 `fields`，命中项带 `FieldHit(field/term/matched/variant/pos)`。② **归一化与变体**：新增 `app/services/text_norm.py`——NFKC 全半角、去零宽/不可见字符、内置约 100 字繁→简表（不引 `opencc`/`pypinyin` 依赖）、丢弃分隔符（还原 `曝 光`/`曝*光`/`曝\n光`），并用「允许插 1~2 个汉字」的容错正则抓 `曝个光`；命中保留「归一文本 → 原文」下标映射，否定窗口/同句/白名单仍按原文语义判定；命中写法回写 `exact / normalized / inserted / synonym / typo`。新增表 `monitor_negative_word_alias`（`synonym`/`variant`/`typo`），迁移脚本已灌入 28 条（曝光←揭露/爆料、强制←强迫/逼迫、投诉←投述/投宿 等）。复合词抑制（「坑位」不算「坑」）改为仅在「原文连续出现该词」时生效，避免把归一化命中全部误杀。③ **分级结论**：`moderation_service.evaluate` 按**不同负面词权重和**（同一词重复出现不重复计，避免刷词）判定 `pass / review / block`；阈值 `MODERATION_REVIEW_WEIGHT=1.8`、`MODERATION_BLOCK_WEIGHT=3.6`，可由 `sys_config`（`moderation_review_weight` / `moderation_block_weight`）覆盖；安全类词在复核线以上直接 `block`；LLM 判定非负面可将 `review` 降级为 `pass`，但**不越过拦截线**（超线仍交人工）。`block` 语义为「入库但冻结」——不物理丢弃（保留申诉与漏报样本），不计入统计、不推送预警、不写事件与倒排；`review` 入库并挂起，**不推送预警**，人工确认后才补发。④ **统计口径修订**：有效数据由「未软删除 ∧ 非误报」扩为「未软删除 ∧ 非误报 ∧ 非冻结（`moderation_conclusion <> 'block'`）」，仍由 `stats.effective_conditions()` 单点实现；`review` 仍计入（内容真实，只是待确认，排除会让看板随复核进度跳动）。⑤ **审核流水**：新表 `moderation_log`（命中词/字段/写法/权重/风险分/规则指纹/模型/耗时/复核状态/片段），`moderation_service.record` 在每次命中判定后写入；提供 `GET /moderation/logs`、`GET /moderation/stats`、`GET /moderation/pending`、`POST /moderation/{id}/review`，权限码 `moderation:log` / `moderation:review`（已绑定 analyst、operator）。⑥ **前端**：新增「内容审核」页（待复核队列 / 审核流水 / 规则命中统计三个页签，含确认放行、判为误报两个裁决动作与阈值展示），菜单与路由按权限码渲染。⑦ **迁移**：新增幂等脚本 `scripts/migrate_moderation.py`（探测 information_schema 后 ALTER 三列、建两张表、补权限与别名），演示库已执行。⑧ **验证**：新增 `tests/test_text_norm.py`（8 项）与 `tests/test_moderation.py`（17 项，含分字段、变体、否定/白名单不回归、权重去重、五档结论），`test_config_guards` 口径条数同步为 3/5/2/1；回归 116 项通过、`ruff check` 通过、`npm run type-check` 与 `build` 通过；事务内端到端实测（回滚不留数据）3 条内容分别落 `pass(1.20)/review(2.50)/block(6.90)`，评论通道 `曝 光` 被归一化命中并标记 `normalized`，有效数据 = 总行 − 冻结 − 误报。⑨ **存量重审**：新增 `scripts/rerun_moderation.py`（`--dry-run` / `--limit`，幂等），按当前规则对历史舆情重新判定，结论变化或无流水时补写 `moderation_log`（reason 前缀「重新审核」），新冻结的撤回已发预警并清倒排；不重调 LLM、不重算风险分、不动事件聚合（事件为增量累计，回溯重算会让历史看板跳变）。演示库已执行：46 条 → pass 40 / review 4 / block 2（变化 6 条，其中「停水+停电+断网」类宿管内容 2 条达拦截线被冻结，含 1 条「应急处理预案」文档属规则误伤、走人工复核否决），补流水 46 条，有效数据 46 → 43 | 用户需求（内容审核场景） |
| v1.26 | 2026-10-26 | **「来源平台」筛选项改为数据驱动（取代 v1.25 的可达白名单）**。用户反馈：适配器已清退小红书/抖音，但来源下拉仍有这两个标签——说明「可采集白名单」这个口径本身不可靠：它靠人判断"哪些平台可能采到"，与真实数据状态脱节（小红书/抖音理论上可经百度结果链接归一产出，于是被白名单保留，实际却零数据）。改法：① `dashboard_service.filterable_platforms` 改为**只返回库中有效数据（`deleted_at IS NULL`）出现过的 `platform_code`**，按数据量降序（`group_by` + `count`），零数据平台一律不出现；采到数据后下一次拉取自动出现，不存在「有数据却筛不到」；② 删除 v1.25 引入的 `core.constants.SEARCH_REACHABLE_PLATFORMS` 白名单常量（口径收敛为"有没有数据"，不再猜"能不能采到"）；③ `GET /dashboard/platforms` 恢复返回全量字典，只承担「编码 → 中文名」解析（列表来源列、详情页、回收站可能出现任意历史编码），看板平台下拉改用 `/posts/filter-options` 的 `platforms`；④ 前端 `usePlatformOptions` 增加 `loaded` 标记：`seed()` 注入的是「有数据的子集」，若据此提前返回，来源列遇到历史/回收站编码就没有中文名可翻译，故 `load()` 改为按「是否拉过全量字典」判断而不再看列表长度；⑤ 造数轮转表保持不含 `campus_wall`（v1.25 已改），否则造数会让标签凭造数数据复活；⑥ 验证：演示库实测 `platform_meta` 15 项 → `filterable_platforms` 7 项（微博 6 / B站 3 / 贴吧 2 / 百家号 2 / 微信公众号 2 / 百度资讯 1 / 新闻媒体 1，按数据量降序），小红书/抖音/知乎/校园墙/官方渠道/百度知道/百度百科/批量导入均因零数据而不再出现；新增 `tests/test_platform_options.py`（造数轮转表不含无采集入口平台、无重复、导入未登记来源归一为 `import`），与排期单测合计 18 项通过；`ruff check`、`npm run type-check`、`npm run build` 全通过 | 用户反馈（已无小红书/抖音采集，仍留来源标签） |
| v1.25 | 2026-10-26 | **「来源平台」筛选项收敛（FR-011 展示口径细化，接口字段不变）**。问题：筛选下拉直接取 `yuqing_source` 全量字典（15 项），其中「校园墙」「官方渠道」没有任何采集入口——校园墙只能靠人工导入、官方渠道连导入都罕见，点开恒为空，属于噪音选项。① 新增口径常量 `app/core/constants.py::SEARCH_REACHABLE_PLATFORMS`（13 个编码），来源为三处：6 个适配器直出的 `platform_code`（bilibili / tieba / baidu_news / weibo / weixin / zhihu，注意微信适配器编码是 `wechat_mp`、落库平台是 `weixin`）、百度结果链接归一（`baidu_news.URL_PLATFORM_MAP`：baijiahao / zhidao / baike / xiaohongshu / douyin / news_media 等）、导入兜底 `import`（未登记来源统一归入）；② 新增 `dashboard_service.filterable_platforms(db)` = 可达集合 ∪ 库中已出现的 `platform_code`，`GET /posts/filter-options` 与 `GET /dashboard/platforms` 均改用它（两个前端下拉——监控列表与看板的平台筛选、以及平台名展示字典同源）；历史或导入数据若确实用了 `campus_wall` / `official`，仍会补回下拉，避免「有数据却筛不到」；③ 造数轮转表 `collect_service.PLATFORM_CYCLE` 去掉 `campus_wall`，改为 `weibo / tieba / xiaohongshu / zhihu / bilibili / baidu_news`，不再制造检索不可达的来源；④ **字典本身不变**（`yuqing_source` 仍保留校园墙/官方渠道，导入「校园墙」内容仍能保留原始归因），只影响「下拉里列什么」；⑤ 验证：用演示库实测 `platform_meta` 15 项 → `filterable_platforms` 13 项，仅 `campus_wall` / `official` 被隐藏；新增 `tests/test_platform_reachability.py`（4 项：可达集合覆盖 URL 归一映射与适配器实际 platform_code、两个不可达平台确实被排除、造数轮转表 ⊆ 可达集合），与 `test_adapter_schedule.py` 合计 19 项通过；`ruff check` 全通过；后端 `--reload` 已热重载，`/health` 200 | 用户要求（去掉搜索结果绝不会出现的来源平台，如校园墙） |
| v1.24 | 2026-10-26 | **占位适配器清退 + 串行排期（FR-006 强化，需求口径不变）**。① **占位清退**：`init_db.py` 删除 4 条预置占位行（`weibo_adapter` / `tieba_adapter` / `xhs_adapter` / `campus_import`，`adapter_class` 指向早已不存在的 `app.collectors.*`）与 `seed_adapters()`；`seed_social_adapters.py` 的 `LEGACY_PLACEHOLDERS` 手工白名单改为**按代码注册表判定**——`register_all()` 之外的 `collect_adapter` 行一律软删，后续新增占位行也不会漏；前端「占位」文本改为「未注册」红标 + 悬停提示（保留可诊断性：红标=库里登记了代码中不存在的适配器）。演示库执行后采集管理 10 行 → 6 行。② **串行排期（核心修复）**：原 `_cron_interval_minutes` 只认 `*/N` 的**间隔**，`M * * * *` 一律按 60 分钟兜底，写死时间槽无效且会随巡检延迟逐轮漂移；新增 `_cron_plan` 解析 `*/N`（相位 0，`N` 整除 60 时对齐整点）、`M * * * *`（相位 M）、`M-N/k` / `M/k`（起始 M、步长 k），间隔无法整除 60 时（如 `*/45`）自动退化为间隔口径；`_adapter_is_due` 改为「`last_run_at` 早于最近一个槽位 `_last_slot` 才到期」，槽位固定不漂移、巡检错过可补跑、首次运行仍按既有口径立即执行（避免登记后空等一小时）；`PATROL_MINUTES=5` 常量化并由调度器 `add_job` 与槽位相位共用。③ **排期唯一口径**：新增 `app/services/adapters/schedule.py`，三个种子脚本（`init_db` / `seed_social_adapters` / `seed_baiyun_keywords`）不再各自维护 cron，统一从 `ADAPTER_SCHEDULE` 取；排期为整点一轮、每 10 分钟一个槽位——`:00 baidu_news`、`:10 weibo`、`:20 bilibili`、`:30 tieba`、`:40 zhihu`、`:50 wechat_mp`（后两者默认停用），相位须是 5 分钟的整数倍，任一时刻只有一个平台在抓（另有 `COLLECT_MAX_CONCURRENCY=1` 与启动抖动兜底）；需要微博半小时一轮时改用 `10-59/30 * * * *`。④ **前端**：采集管理「调度周期」列由 cron 原文改为可读文案（`每小时 :10` / `每 30 分钟`）并保留原文 tooltip，顶部说明补充错峰串行口径，执行 `seed_social_adapters.py` 后的提示文案同步更新。⑤ **验证**：新增 `tests/test_adapter_schedule.py`（15 项，纯函数不写库：表达式解析、槽位命中/不重复/补跑、`*/N` 间隔口径、首次运行、停用/未注册/running 防重叠、排期表相位对齐与槽位不重叠、排期表与 `register_all()` 一致）；`test_collect_safety` / `test_adapter_multientry` / `test_detail_enrich` / `test_publish_time_policy` 共 61 项通过；`ruff check` 全通过；前端 `npm run type-check` 与 `npm run build` 退出码 0。 | 用户要求（删除占位适配器并按推荐串行排期） |
| v1.23 | 2026-10-26 | **多入口采集扩展（同源归一）**。设计原则：**同一平台的不同入口共用 `platform_code`**，不新增平台维度、不重复抓同一批列表——采集管理里仍是一条适配器，靠 `lastMetrics` 细分字段区分入口产出。① **B站评论区**（`platform_code=bilibili`）：新增 `_attach_comments`，用官方 wbi 评论接口 `x/v2/reply/wbi/main`（与搜索同一套签名，属官方公开接口）取一页热评并入 `content`，`-412` 视为风控并熔断；配置 `COLLECT_BILIBILI_COMMENTS_ENABLED=true` / `COLLECT_BILIBILI_COMMENT_VIDEOS=3` / `COLLECT_BILIBILI_COMMENT_CHARS=1200`；实测 20 条视频中成功并入 3 个视频评论。② **贴吧吧内列表**（`platform_code=tieba`）：新增 `_fetch_bar_list`，打开 `f?kw=主体词` 主题列表补搜索入口漏掉的吧内讨论；列表页无发帖时间，用「最后回复时间」近似（`MM-DD` 按当年、未来日期回退一年），解析不到则留空并按「缺时间丢弃」处理；配置 `COLLECT_TIEBA_BAR_ENABLED=true` / `COLLECT_TIEBA_BAR_ITEMS=8`。③ **微博话题**（`platform_code=weibo`）：`_queries` 把 `#主体词#` 话题搜索排在最前，仍走 `s.weibo.com` 登录态 Cookie（实测页面结构与搜索同构，`card-wrap`/`feed_list_content` 可直接复用解析），实测单轮返回 23 条话题内容；配置 `COLLECT_WEIBO_TOPIC_ENABLED=true`。④ **知乎**（新增适配器 `zhihu`，**默认停用**）：站内搜索需 `x-zse-96` 签名、未登录问答页实测 403，故只做「搜索引擎 `site:zhihu.com` 发现 + 摘要降级」——用百度移动端发现链接，按链接前后片段做通用文本提取，不依赖易变的选择器，取不到日期即不入库；配置 `COLLECT_ZHIHU_ENABLED=false` / `COLLECT_ZHIHU_QUERIES=2`；百度移动端命中验证页时按风控熔断，并在日志给出「配置 BAIDU_COOKIE」的定制提示（`fetch_html` 新增 `block_reason` 参数）。⑤ **黑猫投诉不接入**：列表页纯 JS 渲染（`data-role` 空容器），数据接口需私有参数（实测 `/api/index/s` 恒返回 `10005 操作失败`、必应无收录），继续尝试属逆向私有接口，与规约非目标「不做反爬突破」冲突。⑥ **种子与字典**：`seed_social_adapters.py` 增加知乎适配器登记（cron `0 */6 * * *`、默认停用）与新入口平台字典补齐逻辑（同源平台不重复登记），已执行。⑦ 测试：新增 `tests/test_adapter_multientry.py`（评论并入/零评论跳过/-412 熔断/预算上限、吧内列表解析与去重与时间近似、话题查询置顶、知乎开关与解析与日期格式），16 项通过，全量回归 202 项通过（0 失败、1 跳过） | 用户要求扩充黑猫/知乎/贴吧吧内/微博话题/B站评论区，并要求同源归一 |
| v1.22 | 2026-10-26 | **详情页正文补全（FR-006 增强，默认关闭）**。① 新增 `app/services/adapters/text_extract.py::html_to_article_text`——去 script/style/noscript/iframe/模板与注释、块级标签转换行、反转义实体、丢弃短行，纯函数便于单测。② 新增 `BaseAdapter.detail_budget(params)` 与 `enrich_posts(posts, budget)`（默认 `return 0`，即不补全）；补全请求复用 `fetch_html` / `fetch_json`，同样受**单轮配额、令牌桶、全局串行门、风控熔断与冷却**约束，失败静默跳过、不影响已抓条目入库。③ 平台实现：B站用官方 `x/web-interface/view` 补 `desc` 与互动数（实测搜索结果 `arcurl` 为 `av` 号，需用 `aid` 查询，同时兼容 `BV`/`bvid`）；百度资讯抓结果链接并用通用正文提取补正文；贴吧抓帖子页首楼 `d_post_content`。微博/微信列表卡片已含正文，不重复抓取。④ 配置：`COLLECT_DETAIL_ENABLED=false`（默认关闭，避免额外消耗配额）、`COLLECT_DETAIL_MAX_PER_RUN=5`、`COLLECT_DETAIL_TIMEOUT_SECONDS=10`、`COLLECT_DETAIL_MIN_CHARS=60`（已有足够正文时跳过）。⑤ 观测：`RunMetrics.enriched` 记录补全条数，随 `lastMetrics` 与采集结果返回。⑥ **明确不做**：代理池、验证码识别、签名/风控 SDK 逆向、浏览器 stealth 规避——均属本规约非目标（NFR 合规约束）。⑦ 测试：新增 `tests/test_detail_enrich.py`（正文提取、开关与配额上限、B站 av/BV 补全与长文跳过、贴吧首楼提取与配额耗尽、百度正文提取与短页拒绝），单测 13 项通过，全量回归 186 项通过（0 失败、1 跳过） | 用户要求「继续执行」P2 |
| v1.21 | 2026-10-26 | **采集安全加固与相关性提升（FR-006 强化，需求口径不变）**。① **频控公共化**：新增 `app/services/adapters/rate_limit.py`——`TokenBucket`（间隔 + 随机抖动，抖动只加不减）、`Quota`（单轮请求硬上限）、`Cooldown`（命中风控后的静默期）、`GlobalGate`（跨适配器全局串行门）、`classify_response`（ok/blocked/retry/fatal 分类）、`retry_delay`（指数退避）；`wechat/throttle.py` 改为转发以保持既有导入兼容，B站/百度资讯/贴吧/微博统一接入 `BaseAdapter.fetch_html` / `fetch_json`，删除各自固定 `sleep`。② **风控熔断**：百度「安全验证」、B站 `-412` / `v_voucher`、微博 `432` / 登录页回落、微信验证码统一走 `mark_blocked`——立即停止本轮并进入冷却（`COLLECT_BLOCK_COOLDOWN_MINUTES` 默认 30 分钟），**不重试、不换 IP、不绕过验证码**，与 specs 非目标一致。百度 PC 入口被拦时保留一次移动端回落，移动端命中风控才熔断。③ **并发与错峰**：新增采集专用线程池 `executor.get_collect_pool()`（`COLLECT_MAX_CONCURRENCY` 默认 1）与 `scheduler._run_collect_with_jitter`（0~`COLLECT_STARTUP_JITTER_SECONDS` 随机延迟），避免多个平台在同一巡检周期同时抓取、把出口 IP 瞬时 QPS 叠成风控特征；通用任务池与采集池隔离。④ **运行指标**：新增 `RunMetrics`（queries/pages/requests/retries/blocked/fetched/skippedNoTime/skippedStale/skippedIrrelevant/ingested/unmatched/duplicated/alerts/durationMs），`collect_adapter` 新增 `last_metrics_json`（`scripts/migrate_collect_metrics.py` 幂等 DDL），`GET /collect/adapters` 返回 `lastMetrics`，前端采集管理弹窗展示「抓取/入库/风控/耗时」并在熔断时提示。⑤ **相关性**：新增 `query_planner.py`，搜索词由「主体词（含别名）× 启用中的负面词」库驱动生成、按 `hit_count` 与 `weight` 排序（`COLLECT_QUERY_PLANNER_ENABLED` / TTL 缓存），词库不可用时回落 `COLLECT_PROBE_WORDS`；新增采集侧粗筛 `_prefilter_posts`，默认只统计 `skippedIrrelevant` 不丢弃（`COLLECT_PREFILTER_STRICT=true` 才丢弃，避免误砍「只说学校不说全名」的讨论）。⑥ **配置**：新增 `COLLECT_REQUEST_JITTER_SECONDS=1.5`、`COLLECT_MAX_REQUESTS_PER_RUN=30`、`COLLECT_BLOCK_COOLDOWN_MINUTES=30`、`COLLECT_MAX_CONCURRENCY=1`、`COLLECT_STARTUP_JITTER_SECONDS=60`、`COLLECT_PREFILTER_STRICT=false`、`COLLECT_QUERY_PLANNER_ENABLED=true`、`COLLECT_QUERY_PLANNER_TTL_SECONDS=300`；微博令牌桶间隔取 `max(COLLECT_REQUEST_INTERVAL_SECONDS, WEIBO_REQUEST_INTERVAL_SECONDS)`。⑦ **测试**：新增 `tests/test_collect_safety.py`（令牌桶间隔与抖动、配额上限、冷却到期、全局串行门、响应分类、熔断后不再发出请求、validator 重试、指标快照字段、搜索词计划与回落），全量回归 172 项通过（0 失败、1 跳过） | 用户要求「按优先级安全地抓取相关数据」 |
| v1.20 | 2026-10-23 | **新增需求：登录图形验证码（FR-001 强化，NFR-021）**。① **服务端生成**：新增 `app/services/captcha_service.py`，用 Pillow 渲染 140×48 PNG（字符集去掉 `0/O/1/I/L`，逐字符随机旋转 + 干扰线 + 噪点），接口只返回 `captchaId` / `image`（data URI）/ `expiresIn` / `maxAttempts`，**答案不出接口**；存储为进程内字典（与登录限流同一口径），多实例部署需替换 Redis。② **有效期与一次性**：`CAPTCHA_TTL_SECONDS` 默认 120s，过期返回 40006；校验通过即从存储删除，同一 `captchaId` 重放返回 40005；单张错误次数达 `CAPTCHA_MAX_VERIFY_ATTEMPTS`（默认 5）即作废，防止在线枚举。③ **接入登录**：`POST /auth/login` 新增可选字段 `captchaId` / `captchaCode`（schema 向后兼容），`CAPTCHA_ENABLED=true` 时缺失返回 40004；验证码先于账号密码校验，避免用错误口令探测账号是否存在。④ **频率限制**：新增 `GET /auth/captcha`，按 IP（`CAPTCHA_IP_LIMIT_PER_MINUTE`，默认 10/分钟）与账号（`CAPTCHA_ACCOUNT_LIMIT_PER_MINUTE`，默认 6/分钟）双维度限流，超限 42901。⑤ **前端**：登录页新增验证码输入项与图片按钮（点击换一张、显示剩余有效期、到期自动刷新、登录失败自动换一张），`authApi.captcha/login` 与 `userStore.login` 保持旧调用方式可用；窄屏（≤400px）收窄图片宽度，避免输入框被挤压。⑥ **测试**：`tests/conftest.py` 以 session 级 autouse fixture 默认关闭验证码（PNG 答案不可 OCR），`tests/test_captcha.py` 9 条用例显式开启覆盖生成/缺失阻止/一次性/过期/错误次数上限/IP 与账号限流/停用开关。⑦ **配置**：新增 `CAPTCHA_ENABLED` / `CAPTCHA_LENGTH` / `CAPTCHA_TTL_SECONDS` / `CAPTCHA_MAX_VERIFY_ATTEMPTS` / `CAPTCHA_IP_LIMIT_PER_MINUTE` / `CAPTCHA_ACCOUNT_LIMIT_PER_MINUTE` / `CAPTCHA_IMAGE_WIDTH` / `CAPTCHA_IMAGE_HEIGHT`；`requirements.txt` 增加 `pillow==12.3.0`，`start-backend.cmd` 依赖自检加入 `PIL` | 用户新增需求（登录验证码） |
| v1.19 | 2026-10-21 | **微信适配器实测校准与演示库落地（承接 v1.18，需求与验收标准不变）**。① **作者字段修正**：实测条目中公众号名在 `<span class="all-time-y2">`，旧结构才是 `<a class="account">`，解析器改为两条路径兼容——修正前 10 条结果 `author` 全空，修正后正常解析（`高校人才网V` / `白云学工` / `白云机电团学` 等）。② **公众号账号入口实测不可用**：`type=1` 对「广东白云学院」「央视新闻」「人民日报」均返回「暂无相关的官方认证订阅号」空结果页，故 `PublicPageProvider.supports` 只声明 `article`，适配器按通道能力过滤内容类型（显式请求不支持类型时告警一次），避免把「入口不可用」伪装成「该关键词没有账号」；账号解析与 `wechat_account` 表保留给后续 `official` / `thirdparty` 通道。③ **正文不可稳定获取**：搜狗跳转链 `/link?url=...` 实测 302 到 `antispider` 验证页，且点击时由前端 JS 追加 `k`/`h` 参数——复现该逻辑属绕过反爬，**不做**；`WECHAT_FETCH_DETAIL` 默认改为 `false`，正文降级为搜索摘要；详情页被拦截时置 `detail_blocked` 只停止抓正文、继续用摘要入库，**不**置 `cookie_expired`、不把整轮误标 failed。④ **URL 收敛**：搜狗链原始长度 400~500+ 字符逼近 `yuqing_post.url` 列宽，归一化只保留 `url` token 参数；仍超 512 时截断并把完整链接写入 `ext_json.fullUrl`（避免严格模式下 DataError 回滚整批）。⑤ **演示库落地验证**：`migrate_wechat_fields.py` 执行成功（新增 `content_type`，13 条存量全部取默认 `post`；`wechat_account` 建表）、`seed_social_adapters.py` 登记 `wechat_mp`（`is_enabled=0`）、`run_adapter_task('wechat_mp')` 真实跑通——`fetched=79 / ingested=1 / unmatched=78 / alerts=1 / task=377 / last_status=success`，落库记录 `platform_code=weixin`、`content_type=article`、`ext_json={keyword,summary,detailFetched:false}`、`publish_time=2018-05-13 21:02:58`（与原文一致，非入库时间）；单页小样本复跑 `fetched=10 / duplicated=1`，验证跨轮幂等。⑥ **验证**：`tests/test_adapter_wechat.py` 26 条全绿（新增搜狗链 token 归一、通道能力过滤、详情被拦不熔断用例），既有数据库无关单测 59 条全绿；README 的适配器清单、脚本表、配置表与已知边界同步更新 | 真实抓取实测（账号入口为空 / 正文跳反爬） |
| v1.18 | 2026-10-21 | **新增需求：微信公众号采集适配器（文章 + 公众号账号，不含视频号）**。① **范围裁定**：视频号无公开 Web 检索入口，自建抓取需客户端协议逆向，明确列为非目标；只做搜一搜/搜狗微信搜索可见的「文章」与「公众号账号」。② **架构**：新增 `app/services/adapters/wechat/`，把「通道 Provider」与「内容类型 Extractor」正交拆开（`provider_base.py` 定义 `SearchItem` / `SearchPage` / `SearchProvider`，`throttle.py` 管令牌桶/配额/重试分类，`parsers.py` 纯函数解析，`article.py` / `account.py` 归一到 `RawPost` 与账号行），后续加内容类型或换数据源互不影响；`WeChatAdapter`（`code=wechat_mp`）只做分页编排，`BaseAdapter.fetch()` 签名与 `collect_service` 主链路不变。③ **风控与频控**：默认 6s/请求 + 1.5s 随机抖动、单轮 40 次请求硬上限、单轮最多抓 8 篇正文；`classify_response` 把「429/5xx（可重试）」与「验证码/登录跳转（必须熔断）」分开——命中验证码零重试、置 `cookie_expired=True`，调度层据此写 `last_status=failed`；**不识别验证码、不轮换 Cookie、不使用代理池**。④ **数据权重**：`yuqing_post` 新增 `content_type`（默认 `post`，微信文章写 `article`），阅读量/在看数进 `ext_json`，**不占用 likes/comments/shares**，热度与传播力统计口径不变；`RawPost` 新增 `content_type` / `extra`，默认值保证导入/造数与既有 4 个适配器行为不变。⑤ **账号口径**：公众号账号不是舆情条目（无正文、无负面词，会被「主体词+负面词」规则全部过滤），单独落 `wechat_account`（`biz` 唯一、幂等 upsert、只覆盖非空字段），作为定向采集信源。⑥ **去重**：新增 `normalize_article_url`（丢弃 `chksm/scene/srcid/key/pass_ticket` 等追踪参数，保留 `__biz/mid/idx/sn`）与 `article_key`，同一文章的不同分享链接只入库一条；不改 `compute_dedup_hash`（避免存量指纹失效导致重复入库）。⑦ **运维**：新增 `scripts/migrate_wechat_fields.py`（幂等 DDL：加列 + 建表，支持 `--dry-run`）、`scripts/probe_wechat_cookie.py`（只读探测入口可用性）、`seed_social_adapters.py` 登记 `wechat_mp`（默认停用，需实测后手动开启）、`.env.example` 补 `WECHAT_*` 配置段。⑧ **验证**：`tests/test_adapter_wechat.py` 23 条离线单测（链接归一/时间/计数/列表页/详情页/令牌桶/重试分类/适配器编排/熔断）全绿；`test_adapter_weibo` 等 59 条既有数据库无关单测全绿；**演示库 DDL 待执行**——本次执行时本机 MySQL 未启动（`127.0.0.1:3306` 连接被拒），迁移脚本与真实抓取实测需在数据库启动后补跑 | 用户需求（微信内容搜索适配器，只做文章与公众号） |
| v1.17 | 2026-10-20 | **放开旧帖限制 + 列表区分「发布时间 / 入库时间」**。① 按需求把 `COLLECT_MAX_AGE_DAYS` 与 `WEIBO_MAX_AGE_DAYS` 设为 `0`（不限制），旧帖也能入库；`_filter_adapter_posts` 在阈值为 0 时跳过新鲜度判断，但**「无发布时间不入库」的约束保留**（该约束用于防止用采集时间冒充发布时间，与新旧无关）。② 监控列表新增「入库时间」列（取 `collect_time`），与「发布时间」（`publish_time`，原文发布时间）并排展示，表头带 tooltip 说明口径；同步压缩内容/判定/来源/互动/操作列宽，避免新增列后横向挤压，「入库时间」用次要色显示以突出发布时间。③ 导出明细（Excel/CSV「舆情明细」sheet）新增「入库时间」列，表头与数据行同步。④ 实测（BJT 统一）：微博 3 条旧帖成功入库，`publish=2013-09-26 18:34 / 2020-10-11 20:36 / 2022-09-23 00:25`，`collect=2026-10-20 12:14`，两列差异清晰；百度 `fetched=38 / skippedStale=0 / skippedNoTime=19 / ingested=1`，确认旧帖不再被时间过滤，无时间结果仍不入库。⑤ 单测：`test_is_stale_filters_old_posts` 显式 monkeypatch 阈值，新增阈值关闭用例。 | 用户需求（放开旧帖 + 列表增加入库时间列） |
| v1.16 | 2026-10-20 | **采集结果入库前强制要求发布时间**（承接 v1.15，用户追问「历史数据时间仍对不上」）。原因：v1.15 只修了解析与新增数据，`ingest_batch` 的 `publish_time or now()` 兜底仍会把解析不到的采集数据写成入库时间，历史脏数据也不会自动修正。① `collect_service` 以 `_filter_adapter_posts` 统一做两道入库前过滤：**无发布时间的采集结果直接丢弃**（`skippedNoTime`，导入数据不受限）、**超 `COLLECT_MAX_AGE_DAYS` 的旧帖丢弃**（`skippedStale`），返回体同步暴露两个计数；② 历史数据核查：12 条存量中 9 条 `publish_time == collect_time`（兜底特征，差 ≤ 1s），真实时间无法从原文还原（百家号跳 `wappass` 验证码、贴吧不可达、百度结果链接为跳转链、PC 详情页为 SPA 空壳），按「宁缺勿错」删除，保留 3 条时间已正确解析的记录（百度文库 2022-05-21、B站 2024-10-21 / 2024-06-01）；③ 时区口径确认：`settings.TIMEZONE = Asia/Shanghai`，`timeutil.now()` 返回 naive 北京时间，MySQL 列为 `DATETIME`（不做时区转换），发布时间与入库时间同源，**不存在时区偏移**，历史偏差根因是解析失败兜底而非时区；④ 实测新口径：百度抓 37 条 → `skippedNoTime=17 / skippedStale=10 / unmatched=10 / ingested=0`，B站 25 条全部超期，说明当前该主体的公开内容以旧文为主，入库为 0 属真实结果；⑤ 单测更新为 `_filter_adapter_posts` 双过滤（10 条）。 | 用户反馈（历史数据发布时间仍与原文不一致） |
| v1.15 | 2026-10-20 | **发布时间口径修正（用户反馈「详情页发布时间与原文对不上」）**。根因两条：① 百度结果对旧内容只给「2026年10月15日」（无时分），`_RE_TIME` 要求必须带 `HH:MM`，漏解析后由 `publish_time or now()` 兜底为采集时间——实测一条 2022-09-08 的旧微博被记成 `2026-10-15 14:34`，并因此入库、打分 58、触发预警；② 微博卡片的时间格式含「2022年09月23日 00:25」「09月06日 15:14」「今天 HH:MM」等多种形态，早期版本未覆盖，同样回落兜底。修复：① `baidu_news._RE_TIME` 与 `_parse_relative` 支持无时分日期、`MM月DD日`（跨年自动回退一年）、`YYYY-MM-DD`；② `weibo` 适配器**发布时间解析失败即跳过不入库**（`skippedNoTime` 计数 + 告警），宁缺勿错，避免「发布时间 = 入库时间」；③ 新增 `COLLECT_MAX_AGE_DAYS`（默认 180，0 = 不限制）在 `submit_adapter_fetch` 入库前统一过滤过期采集结果，返回体新增 `skippedStale`——防止搜索入口的多年前旧帖被当成近期舆情推成预警；导入的真实历史数据不受影响；④ 数据修复：删除 4 条「发布时间 = 采集时间」的历史脏数据（3 条微博 + 1 条百度归一的 2022 年旧帖），预聚合待调度重建；⑤ 新增 `tests/test_publish_time_policy.py`（9 条）覆盖百度时间解析与新鲜度过滤。**已知现状**：微博近期关于该校的负面内容为空，删除旧帖后微博平台暂无数据（采集返回 `fetched=24 / unmatched=24`），属真实结果而非故障。 | 用户反馈（发布时间与原文链接不一致） |
| v1.14 | 2026-10-20 | **测试数据治理（运维流程约束，不改需求与验收标准）**：pytest 直接运行在演示库上，每个用例都会创建「测试主体{时间戳}」「测试负面{N}」、上传 `posts.csv`/`errors.csv`、造 `example.com` 舆情与「自动化批量忽略」工单，此前跑完不清理导致演示库累积 101 条测试舆情、101 个测试主体、68 个测试负面词、118 个测试任务。① `scripts/clear_demo_data.py` 新增 `--include-test-artifacts`：清理测试主体/测试负面词及其关联规则、备注命中「自动化/流转至」的工单、文件名命中 `posts.csv`/`errors.csv` 的导入任务、含「测试」的白名单，均支持 `--dry-run` 预演；② README「验证与测试」补充**跑完 pytest 必须执行清理**的固定流程与复核口径（按 `source_type`/`platform_code` 核对只剩真实数据）；③ 演示库已按该流程清理，剩余 16 条真实采集舆情、5 个主体词、40 个负面词、75 条规则、7 条预警。 | 用户要求（引入测试数据后必须删除） |
| v1.13 | 2026-10-20 | **采集管理弹窗可用性修复（展示口径细化，接口字段不变）**：① 弹窗宽度 720px → `min(900px, 94vw)`，重排列宽（编码列加宽防折行、时间列 `nowrap`）并把「操作」列 `fixed="right"` 固定，修复窄屏下「立即采集」按钮被横向滚动遮挡；② 占位适配器不再渲染禁用按钮，改为「占位」文本，减少无效操作入口；③ `adapter_to_dict` 把 `running` 且超过 `RUNNING_TIMEOUT_MINUTES`（30）的状态展示为 `timeout`（前端 warning 标签），避免进程重启后长期显示「运行中」误导——此前 `baidu_news` 自 10-15 起一直显示 running；④ 种子脚本 `LEGACY_PLACEHOLDERS` 增加 `tieba_adapter`，清掉与真实 `tieba` 重复的占位条目（列表 7 行 → 6 行）。验证：`npm run type-check` 与 `build` 通过；接口返回 `baidu_news` 由 `running` 归一为 `timeout`。 | 用户反馈（采集管理弹窗「立即采集」被遮挡） |
| v1.12 | 2026-10-20 | **新增需求：微博公开搜索采集适配器（小红书/抖音仍为占位）**。① **选型依据（实测）**：带登录 Cookie 请求 `m.weibo.cn/api/container/getIndex` 返回 `{"ok":-100}` 且 cards 为空；同一 Cookie 下 `s.weibo.com/weibo?q=...` 正常返回 25 个 `feed_list_item` 卡片，故以**登录态网页版搜索结果**为主路径，未采用游客态 `genvisitor` 方案（链路更长且易失效）。② **后端**：新增 `app/services/adapters/weibo.py`——卡片正则解析、`parse_weibo_time`（刚刚/x分钟前/今天/昨天/MM月DD日/YYYY年MM月DD日/ISO/英文格式）、互动数解析（只取 `<a>` 内文本，规避 suda-data 中 seqid 长数字误判）、正文清洗（HTML 实体解码 + 私有区 emoji 剔除 + 「展开c/收起d」后缀 + `mask_text` 脱敏）、`_is_stale` 旧帖过滤；`base.py` 新增 `max_queries` / `limited_queries`（防探测词组合把请求量放大到 26 次/轮）；`config.py` 新增 `COLLECT_MAX_QUERIES`(4)、`WEIBO_COOKIE`、`WEIBO_REQUEST_INTERVAL_SECONDS`(5)、`WEIBO_MAX_AGE_DAYS`(180)，`.env.example` 补齐整个采集段。③ **状态口径**：`submit_adapter_fetch` 透传 `cookieExpired`，`run_adapter_task` 据此写 `last_status=failed`——此前凭据失效会显示「success 但 0 条」，把可诊断问题伪装成正常空结果。④ **运维脚本**：新增 `scripts/seed_social_adapters.py`（幂等登记 `weibo` 适配器行 `*/60 * * * *`、软删 `weibo_adapter` 占位行，支持 `--dry-run`）与 `scripts/probe_weibo_cookie.py`（只看卡片数与登录墙，不打印凭据）。⑤ **前端**：采集管理弹窗在 `cookieExpired` 时红字提示更新 `WEIBO_COOKIE`，占位说明文案改为「小红书/抖音等」。⑥ **验证**：新增 `tests/test_adapter_weibo.py`（13 条离线单测，不联网不依赖数据库）全绿；真机联调主体词 `fetched=29 / ingested=0（全部未命中主体词+负面词）`，负面词组合 `fetched=9 / ingested=3 / alerts=3`（`model_version=deepseek-flash`），旧帖过滤生效 `skippedOld=6`（含 2013/2022 年内容）。⑦ **已知边界**：登录态批量搜索存在限流风险，单轮查询数封顶 4、间隔 5s；当前 Cookie 的 `ALF` 约 2026-11-19 到期，失效后需更新 `WEIBO_COOKIE`（`last_status` 会转 failed 并在日志给出明确告警）。 | 用户需求（提供微博登录态 Cookie，要求先只落地微博适配器） |
| v1.11 | 2026-10-19 | **实现期增量修订（不改变需求与验收标准，细化实现口径 + 性能修复）**：① **批量入库的 LLM 复核改为「按任务抽样」**——新增配置 `INGEST_LLM_MAX_PER_TASK`（默认 5，`.env.example` 同步），`ingest_batch` 新增 `llm_budget` 参数，导入/造数/采集任务在 `CHUNK_SIZE` 分批之间**共享同一额度**，额度耗尽后改走规则打分（`model_version=rule`，语义仍是 FR-016 允许的规则结果）；详情页单条「重新分析」不受限。动机：逐条同步调用 LLM（实测约 3s/条）会让网络密集任务长期占满 `TASK_WORKERS=4` 线程池，饿死聚类等 CPU 任务（NFR-004「服务不阻塞」/ NFR-012「降级不影响入库」）。实测：造数 60 条由 **115.65s → 14.21s**，`test_cluster_task` 不再超窗。② **入库管线批量化**：平台权重预取（`_source_weight_map`）、内容指纹分片批量探测（`_existing_dedup_hashes`，分片 500）、倒排表合并写入（`build_term_rows`），单条舆情的额外 SQL 由 4~5 次收敛为整批 3 次（沿用 SAVEPOINT + `IntegrityError` 兜底，幂等口径不变）。③ **预警规则保存**：逐档 `SELECT` 改为整批取回后按 `level` 建索引（`alert_service.update_rules`）。④ **测试可信度**：`test_import_negative_only` 改为用例自带主体词与组合规则（不再依赖演示库当前主题词），异步任务轮询改为「截止时间 + 指数退避」（`wait_for_task`，90s），新增数据库无关单测 6 条（`test_task_polling.py` / `test_ingest_terms.py`）。⑤ 验证：`python -m pytest -q` 全绿（80 用例 / 1 skip，含端到端 AC 链路）、`npm run type-check` 与 `npm run build` 均退出码 0 | 项目体检（`project-check-report.md`）P1/P2 项闭环 |
| v1.10 | 2026-10-16 | **展示口径细化（FR-016 / AC-002 / EDGE-015 措辞细化，`model_version` 取值扩展，接口契约字段名不变）**：详情页「分析模型」此前只显示占位值 `llm`，无法看出用的哪个模型。① 后端：`llm.py` 新增 `format_model_version()` / `is_llm_version()` 与 `chat_json_with_model()`（返回解析结果 + 实际调用模型名，`chat_json()` 改为其薄封装、行为不变）；`analysis_service.analyze` 与 `ai_service.ask` 在 LLM 成功时把 `yuqing_analysis.model_version` 写为**真实模型名**（当前 `deepseek-flash`，长度按列宽 VARCHAR(32) 截断），降级仍为 `rule-fallback`、未启用 LLM 为 `rule`；② 前端：详情抽屉「分析模型」按口径渲染为 `deepseek-flash（LLM 复核）` / `规则引擎（LLM 降级回落）` / `规则引擎（未启用 LLM）`，AI 问答标签改为「DeepSeek 增强（模型名）」（判定由 `=== 'llm'` 改为排除规则侧取值）；③ 存量数据：新增幂等运维脚本 `scripts/normalize_model_version.py`（支持 `--dry-run`）把历史 `model_version='llm'` 回填为当前配置模型名，演示库已执行：13 条 `llm` → `deepseek-flash`；④ 验证：真实调用返回 `raw_model=deepseek-flash` 且落库值一致；`pytest tests/test_api_flow.py -k "ai_ask or posts"` 通过（另有两项既有失败与本次无关：`test_import_negative_only` 依赖已停用的「深大食堂」主体词、`test_cluster_task` 为异步任务超时） | 用户验收反馈（详情页「分析模型」只显示 llm） |
| v1.9 | 2026-10-15 | **新增需求：定时自动采集可启停 + 前端采集管理**。① 后端：`collect_service` 新增 `set_adapter_enabled` / `due_adapter_codes` / `run_adapter_task` 等（cron 简化解析支持 `*/N`，其余 60 分钟兜底；到期判定=启用+已注册+超间隔+无进行中，超 30 分钟可重跑）；新增接口 `PUT /api/v1/collect/adapters/{code}/schedule`（鉴权 `collect:import`，审计留痕）；调度器新增 `run_due_adapters` 巡检 job（每 5 分钟，到期适配器投入线程池执行）。② 前端：监控列表新增「采集管理」按钮与弹窗（适配器列表/自动采集开关/立即采集/上次运行状态），占位适配器禁用操作；`api/index.ts` 新增 `scheduleAdapter`。③ 默认值：`baidu_news` 默认启用（每 30 分钟），`bilibili`/`tieba` 默认停用（被风控/网络不可达，避免失败任务噪音），可随时在弹窗切换。④ 验证：到期判定正确；调度器 16:06 自动提交采集并回写 `last_status=success`；task 153 抓取 312 条、入库 0（全部被 `dedup_hash` 幂等拦截）；前端 `npm run build` 通过。⑤ 采集结果明细：`submit_adapter_fetch` 返回 `ingested`/`unmatched`/`duplicated`/`alerts`，前端提示区分「入库 X 条」与「入库 0 条（过滤 N 条）」，消除「抓取数百条却无数据」的困惑；`COLLECT_PROBE_WORDS` 调整为口语化组合（避雷/后悔/吐槽/劝退/差评/坑人/退学…）。⑥ 模型对齐上游：默认 `DEEPSEEK_MODEL` 由 `deepseek-chat` 改为 `deepseek-flash`（上游模型列表显示名为 DeepSeek-V4.1-Flash，调用 ID 为 `deepseek-flash`；传 `deepseek-v4.1-flash` 会被上游 400 拒绝），实测连通与负面判定均正常 | 用户新增需求（定时自动采集可启停 + 一键采集） |
| v1.8 | 2026-10-15 | 缺陷修复（用户验收反馈：非百度来源的内容都显示为「百度资讯」）。**口径修正：来源展示真实平台，百度只是搜索入口**。① 百度适配器新增 `URL_PLATFORM_MAP` 按结果链接域名归一 `platform_code`：`tieba.baidu.com→贴吧`、`baijiahao.baidu.com / mbd.baidu.com→百家号`、`mp.weixin.qq.com→微信公众号`、`zhidao→百度知道`、`baike→百度百科`、`weibo/zhihu/bilibili/xiaohongshu/douyin→对应已有平台`、`.gov.cn/.edu.cn/主流媒体域→新闻媒体`；未命中的保留 `baidu_news`（百度域内容如百度文库）；② 来源字典新增 5 项：`baijiahao` 百家号 / `weixin` 微信公众号 / `zhidao` 百度知道 / `baike` 百度百科 / `news_media` 新闻媒体（种子脚本 `seed_baiyun_keywords.py` 幂等写入）；③ 验证：清空重采 180 条，入库 10 条来源分布为 贴吧 2 / 百家号 4 / 微博 1 / 微信公众号 1 / 新闻媒体 1 / 百度资讯 1（百度文库），前端来源筛选与分布图自动生效（走 `yuqing_source` 字典）。已知边界：LLM 复核对个别边界样本（如「报考须知：强制实习不留宿」）判定存在波动（temperature=0.2），可经误报标记人工修正并进入误报池调优 | 用户验收反馈（来源显示不准） |
| v1.7 | 2026-10-15 | 缺陷修复与严格化（用户验收反馈：真人看不出负面也被评 40 分、疑问帖被当负面）。**口径不变（只让负面词入库），收紧实现**：<br/>① **采集源头**：百度适配器不再把搜索词（含「投诉/曝光」等探测词）注入正文参与匹配——此前会污染 dedup 指纹并造成关键词误命中；<br/>② **规则层**：matcher 新增疑问句抑制（保守特征集：`？`结尾/`吗`结尾/请问·求助·咨询·求问·想知道开头/是否·有没有·是不是——提问是寻求信息不是负面断言；不收录「什么/怎么样/怎么办」避免误杀真抱怨）；种子脚本新增 16 个正面语境白名单词（超爽/不错/表扬/欢迎报考等）；<br/>③ **LLM 严格复核**：`precision` 模式 prompt 增加严格负面判定标准（疑问求助帖/负面词处于正面语境/官网百科招生等中性信息 → `isNegative=false`，需给 notNegativeReason）；`_sanitize_llm_result` 对 `isNegative=false` 强制压分为观察级（风险分 ≤20，低于预警线 50）、情绪中性、摘要记录判定原因，从机制上保证**非负面不预警**；LLM 异常仍回落规则打分（EDGE-015 不变）；<br/>④ **配置修正**：发现演示库 `sys_config.llm_enhance=false` 导致 LLM 复核整体失效（界面显示 `rule` 而非 `llm`），已置回 true；<br/>⑤ **验证**：清空旧采集数据重采——抓取 173 条，入库 122→10 条，其中 8 条非负面被 LLM 压至 20 分观察级（摘要含原因），2 条真负面（「一学期两万八天天中午停电」微博投诉、「避雷指南别踩这个坑」）保留 58 分并触发预警 | 用户验收反馈（负面识别不准） |
| v1.6 | 2026-10-15 | **新增需求：真实采集适配器（FR-006 增量）+ 主题切换为「广东白云学院」**。<br/>① **适配器实现**：新增 `app/services/adapters/`（`base.py` 统一基类 + `bilibili.py` / `tieba.py` / `baidu_news.py`），只抓取无需登录的公开搜索结果，支持翻页（`COLLECT_MAX_PAGES`，默认 2）与低频（`COLLECT_REQUEST_INTERVAL_SECONDS`，默认 3s），凭据（`BILIBILI_COOKIE` / `BAIDU_COOKIE`）从 `.env` 读取；B站含 WBI 签名与游客 buvid3 申请，百度含壳页重试与 UTF-8 编码修正（修复风控页标题乱码导致检测失效）。**实测边界**：B站未登录时搜索接口返回风控空响应（`v_voucher`），稳定使用需 `.env` 配置含 SESSDATA 的 Cookie；贴吧域名在当前部署网络不可达（超时）；百度对无 Cookie 的高频请求间歇性返回「百度安全验证」壳页，重试可部分恢复——三者均为优雅降级（告警 + 返回空结果），绝不阻塞请求链路；微博/小红书仍为占位（见非目标 1）。适配器在应用启动时经 `register_all()` 注册，可经 `POST /api/v1/collect/adapters/{code}/run` 触发，抓取结果走既有 `ingest_batch` 管线（负面过滤 / 打分 / 预警复用），`source_type='adapter'`；<br/>② **主题关键词**：新增幂等种子脚本 `scripts/seed_baiyun_keywords.py`——主体词「广东白云学院」（别名：广白,白云学院,广东白云）+ 29 个校园负面词 + 40 条规则（窗口 30 字、启用否定词识别），停用 init_db 预置的 4 个深大演示主体词，补充来源平台字典 `bilibili`/`baidu_news` 与三个适配器登记行；<br/>③ **模拟数据清理**：新增幂等脚本 `scripts/clear_demo_data.py`（支持 `--dry-run`），清除 `source_type='generate'` 的模拟舆情及全部衍生数据（倒排/分析/预警/发送日志/派单/传播/事件/聚类/预聚合），演示库已执行：清理 1258 条模拟舆情与 23 条旧验收残留；<br/>④ **历史数据导入验证**：新增 `scripts/make_sample_history.py`（44 行真实感样本）与 `scripts/import_history.py`（导入 + 打分/预警验证摘要）。实测：负面行 30/30 全部入库，正面行与噪声行 14/14 被 unmatched 过滤，触发预警 20 条（low 19 / mid 1），风险分 Top 为「食堂老鼠曝光 79 分」「饭菜异物 69 分」；样本中「一直不退费」被否定词识别正确过滤（机制符合设计，样本已修正文案）；<br/>⑤ 新增配置项：`COLLECT_KEYWORD`（默认广东白云学院）、`COLLECT_MAX_PAGES`、`COLLECT_REQUEST_INTERVAL_SECONDS`、`COLLECT_USER_AGENT`、`BILIBILI_COOKIE`、`BAIDU_COOKIE` | 用户新增需求（真实爬虫 + 广东白云学院主题） |
| v1.5 | 2026-10-14 | **新增需求：模型配置管理（FR-052）**。① 新增 `sys_model` 表（`name` / `model_type` / `api_base` / `api_key` / `temperature` / `max_tokens` / `top_p` / `timeout_seconds` / `is_enabled` / `is_default` / `remark`），`api_key` 以 Fernet 加密落库、接口只回显掩码（NFR-008），`name` 逻辑唯一（软删除行不占用）；② 新增接口 `GET/POST /system/models`、`GET /system/models/types`、`PUT/DELETE /system/models/{id}`、`PUT /system/models/{id}/status`、`PUT /system/models/{id}/default`，统一 `/api/v1` 前缀与 `{code,message,data,traceId}` 响应体，鉴权码 `system:model`，写接口带乐观锁 `version` 与操作日志；**「当前使用」全局唯一**：设为当前会清空其它行，禁用/删除当前项后自动切换到其它启用项，有启用模型时保证必有一条当前使用（为空时不强造）；③ 新增前端「系统管理 → 模型配置」页面（列表 / 新增 / 编辑 / 删除 / 启停 / 设为当前，含筛选、空态与 768px 断点横向滚动）；④ 生成方式仍为 `init_db.py` 的 `create_all`（项目无 Alembic），不预置种子行，避免与「模型与灵敏度」的环境变量口径混淆；⑤ **未接入调用链路**：`llm.py` 仍按环境变量 `DEEPSEEK_*` 调用，本版交付配置管理本身，把「按 `sys_model` 解析接入参数」列为后续项 | 用户新增需求（模型配置界面） |
| v1.4 | 2026-10-13 | 缺陷修复（承接 v1.3 遗留项）：**修复 `collect_service.build_rows` 平台归一化空操作**。新增 `normalize_platform()`：命中编码直接使用 → 命中中文名转成对应编码 → 未登记的自定义来源归入 `import`；`build_rows` 入参由 `platform_codes: set[str]` 改为 `platform_map: dict[str, str]`（编码 → 中文名），导入文件里的中文平台名不再被原样写入 `platform_code`。新增幂等运维脚本 `scripts/normalize_platform_codes.py`（支持 `--dry-run`）归一存量数据：同步重算 `dedup_hash`（指纹含平台编码，避免归一后重复导入被放行）、重算受影响事件的 `platform_count`、按需删除冲突预聚合行并重建 `yuqing_stat_daily`。演示库已执行：归一 21 条（`校园墙` → `campus_wall`）、删除 2 条冲突预聚合行并重建 208 行。验证：来源分布不再出现重复「校园墙」；按 `campus_wall` 筛选由 183 条修正为 216 条，返回行编码全部规范 | 交付验证（来源分布重复项与平台筛选失效） |
| v1.3 | 2026-10-13 | 展示口径约定（不改变需求与验收标准、不改接口契约）：**舆情的「来源」在界面上一律展示 `yuqing_source.name` 中文名，接口仍返回 `platform_code`**，由前端 `usePlatformOptions` 统一映射（模块级单例缓存，优先复用筛选条件接口已返回的平台列表，避免重复请求；未命中字典时回落编码本身）。覆盖监控列表、看板最近舆情、看板「来源平台分布」与分析「来源平台风险概览」图表、传播图谱平台节点与平台分布、检索结果、详情抽屉、我的待办、归档中心、回收站、预警中心；报表与导出文件保持机器可读口径，仍输出 `platform_code`。**遗留缺陷（未在本版修复）**：`collect_service.build_rows` 的平台归一化分支为空操作（`platform_code = platform_raw or "import"` 被重复赋值，注释声称的「按中文名归一到编码、未登记归入导入来源」并未生效），导入文件里的中文平台名会被原样写入 `platform_code`；当前演示库中因此存在 21 条 `platform_code='校园墙'` 的记录，导致来源分布出现两个「校园墙」 | 交付验证（来源列可读性反馈） |
| v1.2 | 2026-10-13 | 缺陷修复（4 项，均为实现与既定需求对齐，不改变需求与验收标准）：<br/>① **图表渲染时序**：`useEcharts` 的 `watch` 改为 `flush: 'post'` 并新增对容器 ref 的监听，容器在 `loading` / `empty` 分支间销毁重建时按当前 DOM 重新 `init`；修复数据看板与分析详情页 8 个图表全部空白（原 `flush: 'pre'` 在 DOM 更新前执行，`chartRef` 为空即静默返回且不再重试）；<br/>② **导出与 Excel 报表**：`report_task.dim_filter` 写入前统一 `datetime → 字符串`（`load_posts` 再还原），修复 `/posts/export` 因 `datetime` 无法 JSON 序列化返回 500；`render_excel` 在 `write_only` 模式下改用行序号判断表头，修复 `WriteOnlyWorksheet has no attribute 'max_row'` 导致 xlsx 报表必失败（AC-012 / FR-035 / FR-036）；<br/>③ **手机号与邮箱脱敏**：`/auth/me`、`/system/users`、`/alerts/duty`、`/alerts/overview.currentDuty` 以及预警发送记录 `target` 一律按 NFR-008 脱敏；写接口忽略含掩码占位符（`*`）的手机号 / 邮箱，避免列表脱敏值经表单回填后覆盖真实数据；<br/>④ **界面一致性**：引入 Element Plus 官方暗色变量并显式覆写 `--el-menu-text-color`，修复深色模式侧栏菜单对比度仅 1.25:1 近乎不可见；`RiskTags` 在归档时不再重复渲染两个「已归档」；`MyTodoView` 的 `el-link :underline="false"` 改为 `underline="never"`，消除逐行废弃 API 告警 | 交付验证（T-20：AC / EDGE 逐条验证与多分辨率截图比对） |
| v1.1 | 2026-10-13 | 实现期增量修订（4 项，均不改变需求与验收标准，仅细化实现口径）：<br/>① **EDGE-020 由「返回 503」调整为「自动回落零依赖哈希向量（`hashing-bigram-v1`）并在界面标注降级」**，使语义检索在未安装 sentence-transformers 时仍可离线可用；真语义模型改为**显式启用**（`EMBEDDING_PROBE_BGE=true`）并在启动期由后台线程探测、带 30s 看门狗超时，**请求路径绝不触发模型加载**（实测：自动探测会因 torch 导入与模型解析争用，使并发请求阻塞 10s 以上）；向量按 `embedding_model` 隔离，模型切换后缓存与检索只使用同模型向量；<br/>② 模拟造数以任务号作为**批次号**参与数据生成，避免重复造数被 `dedup_hash` 全量拦截；<br/>③ 导入/造数/聚类/向量化/报表任务在提交后台线程前**先提交事务**，避免子会话读不到任务行导致状态滞留 `queued`；<br/>④ `alert_send_log` 定位为**纯追加审计日志**（不引入软删除），查询与统计不再过滤 `deleted_at` | 开发实施验证（T-07/T-11/T-13/T-17 联调） |
| v1.0 | 2026-10-12 | 定稿生效：人工闸门二评审通过，状态由「草稿」改为「已生效」；正文内容不变（仅版本号与状态变更），确认语义检索采用本地 embedding + 向量列、DeepSeek 默认开启且规则降级、风险分口径唯一化 | 人工闸门二通过 |
| v0.1 | 2026-10-12 | 初稿：基于原始需求 + 结构化提示词 + 三轮评审（功能完整性 A-1～A-12 / 技术可行性 B-1～B-12 / 边界异常 C-1～C-12）合并去重为 R-01～R-27，经人工闸门一全部采纳后落盘；确定语义检索采用本地 embedding + 向量列、DeepSeek 默认开启且规则降级 | 原始需求 + 三轮评审汇总 |

## 12. 附录

### 12.1 菜单树与基线映射（对应 R-13）

```
├── 数据看板 Dashboard            ← 原「后台控制面板」
│   ├── 可视化区（趋势 / 情绪指数 / 热度榜 / 分布）
│   ├── 概览卡片
│   ├── 最近负面舆情
│   └── 快捷 AI 问答
├── 监控列表 Monitor
│   ├── 舆情列表（筛选 / 排序 / 批量操作）
│   ├── 我的待办（仅处置人可见）
│   ├── 回收站
│   └── 归档中心
├── 分析详情 Analysis
│   ├── 情感倾向分析
│   ├── 热点话题聚类
│   └── 传播路径与影响力
├── 预警中心 Alert
│   ├── 预警列表
│   ├── 分级规则与静默期
│   ├── 值班表
│   └── 通知发送记录
├── 报表中心 Report
│   ├── 日报 / 周报生成
│   ├── 自定义区间报表
│   └── 导出任务与下载
└── 系统管理 System               ← 原「系统设置」+「舆情关键词设置」
    ├── 关键词设置（主体词 / 负面触发词 / 白名单 / 推荐）
    ├── 模型与灵敏度
    ├── 短信接口 / 邮箱接口
    ├── 用户与角色管理
    ├── 操作日志审计
    └── 系统参数与字典
```
> 基线四层菜单（后台控制面板 / 舆情关键词设置 / 舆情列表 / 系统设置）均已保留：关键词设置与系统设置归入「系统管理」，舆情列表对应「监控列表」。

### 12.2 角色 × 功能权限矩阵（对应 R-13）

| 功能 | super_admin | analyst | operator | viewer |
| --- | --- | --- | --- | --- |
| 数据看板查看 | ✅ | ✅ | ✅ | ✅ |
| 快捷 AI 问答 | ✅ | ✅ | ✅ | ❌ |
| 监控列表查看 | ✅ | ✅ | ✅ | ✅ |
| 舆情详情 / 传播图谱 | ✅ | ✅ | ✅ | ✅（只读） |
| 情感分析 / 聚类执行 | ✅ | ✅ | ❌ | ❌ |
| 语义检索 | ✅ | ✅ | ✅ | ❌ |
| 派单 / 工单流转 / 归档 | ✅ | ✅ | ✅（仅本人工单） | ❌ |
| 标记误报 / 撤销 | ✅ | ✅ | ✅ | ❌ |
| 舆情删除 / 回收站恢复 | ✅ | ❌ | ❌ | ❌ |
| 预警查看 / 确认 | ✅ | ✅ | ✅（本人或兜底） | ✅（只读） |
| 预警规则 / 值班表配置 | ✅ | ❌ | ❌ | ❌ |
| 报表生成 / 下载 | ✅ | ✅ | ❌ | ❌ |
| 数据导出（明细） | ✅ | ✅ | ❌ | ❌ |
| 关键词配置 | ✅ | ❌ | ❌ | ❌ |
| 模型与灵敏度 / 通道配置 / 阈值 | ✅ | ❌ | ❌ | ❌ |
| 用户与角色管理 | ✅ | ❌ | ❌ | ❌ |
| 操作日志审计 / 导出 / 保留期 | ✅ | ❌ | ❌ | ❌ |

### 12.3 风险分与等级映射（对应 R-09）

| 风险分区间 | 负面等级 | 默认预警档 | 通知渠道 |
| --- | --- | --- | --- |
| 0–39 | 轻微抱怨 | 不预警（仅入库与看板） | — |
| 40–49 | 轻微抱怨 | 不预警（仅入库与看板） | — |
| 50–69 | 明显投诉 | 低档 | 站内信 + 邮件 |
| 70–89 | 明显投诉 | 中档 | 短信 |
| 90–100 | 重大危机 | 高档 | 电话 + 短信 + 邮件 |

> 参考实现 `code/舆情监控工作流V2.py` 的 `≥70 红 / 40–69 橙 / <40 蓝` 仅作为路由演示阈值，本规约以本表为唯一口径；两级阈值均可由管理员在 `alert_rule` 中配置，且必须保持区间连续、左闭右开、最高档闭区间。

### 12.4 待确认项

本期无（原结构化提示词中的不确定项已由人工闸门一全部裁决：语义检索方案、DeepSeek 默认行为、R-01～R-27 全部采纳）。
