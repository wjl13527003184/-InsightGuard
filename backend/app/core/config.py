"""全局配置：所有可调参数集中在此，可通过 `.env` 或环境变量覆盖。

对应规约 NFR-018（配置化）与 FR-037/FR-038/FR-039（灵敏度、通道、阈值可配置）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.logging import get_logger

# backend/ 目录（config.py -> core -> app -> backend）
BACKEND_DIR = Path(__file__).resolve().parents[2]
# 项目根目录（backend 的上一级）
PROJECT_DIR = BACKEND_DIR.parent

logger = get_logger(__name__)

#: 开发期占位 JWT 密钥。非 dev 环境仍使用该值时拒绝启动（AGENTS.md 硬性约束 #6）。
#: 长度刻意保持 >= 32 字节，避免 PyJWT 抛 InsecureKeyLengthWarning 淹没真实告警。
DEV_SECRET_KEY_PLACEHOLDER = "dev-only-insecure-placeholder-key-do-not-use-in-production"

#: 视为弱口令的取值，非 dev 环境命中即拒绝启动。
WEAK_PASSWORDS = frozenset({"", "123456", "password", "admin", "admin123", "root", "changeme"})

#: 判定为「本地开发」的环境名，仅这些环境允许沿用默认口令与占位密钥。
DEV_ENVS = frozenset({"dev", "local", "test"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---------- 应用 ----------
    APP_NAME: str = "舆情分析平台"
    APP_ENV: str = "dev"
    DEBUG: bool = True
    API_PREFIX: str = "/api/v1"
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8000,http://127.0.0.1:8000"
    )
    TIMEZONE: str = "Asia/Shanghai"

    # ---------- 数据库 ----------
    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 3306
    DB_USER: str = "root"
    DB_PASSWORD: str = "123456"
    DB_NAME: str = "yuqingfenxi"
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_RECYCLE: int = 3600

    # ---------- JWT 与账号策略 ----------
    # 开发期占位密钥：非 dev 环境仍为该值时启动会被拒绝（见 validate_runtime_config）。
    # 生产部署必须在 .env 中覆盖为 32 位以上随机串。
    SECRET_KEY: str = DEV_SECRET_KEY_PLACEHOLDER
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 10080
    #: 刷新令牌接口的 IP 频率上限（v1.31）：防止被用来做令牌爆破/探测。
    REFRESH_RATE_LIMIT_PER_MINUTE: int = 30
    LOGIN_MAX_FAIL: int = 5
    LOGIN_LOCK_MINUTES: int = 15
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 10

    # ---------- 登录验证码（v1.20 增量）----------
    # 默认开启；置 false 时 `GET /auth/captcha` 返回 enabled=false、登录不校验，
    # 仅用于自动化测试与紧急停用（停用会削弱暴力破解防护，生产环境不应关闭）。
    CAPTCHA_ENABLED: bool = True
    # 验证码字符数（去掉了 0/O/1/I/L 等易混淆字符，统一大写）
    CAPTCHA_LENGTH: int = 4
    # 有效期（秒）：过期必须重新获取
    CAPTCHA_TTL_SECONDS: int = 120
    # 单张验证码允许的错误次数，达到上限即作废（防止枚举）
    CAPTCHA_MAX_VERIFY_ATTEMPTS: int = 5
    # 获取频率限制：同一 IP / 同一账号每分钟最多获取次数
    CAPTCHA_IP_LIMIT_PER_MINUTE: int = 10
    CAPTCHA_ACCOUNT_LIMIT_PER_MINUTE: int = 6
    # 图片尺寸（像素），默认 140×48，兼顾清晰度与移动端宽度
    CAPTCHA_IMAGE_WIDTH: int = 140
    CAPTCHA_IMAGE_HEIGHT: int = 48

    # 演示/测试数据初始化口令：`scripts/init_db.py` 播种账号与 `tests/conftest.py` 登录
    # 共用此一处定义。部署前必须在 .env 覆盖；非 dev 环境为弱口令时拒绝启动。
    DEMO_SEED_PASSWORD: str = "admin123"

    # ---------- 导入 / 导出 ----------
    IMPORT_MAX_FILE_MB: int = 20
    IMPORT_MAX_ROWS: int = 100000
    IMPORT_ASYNC_THRESHOLD_ROWS: int = 2000
    EXPORT_MAX_ROWS: int = 200000
    BATCH_MAX_IDS: int = 500

    # ---------- 采集适配器（FR-006 v1.6 增量）----------
    # 只抓公开搜索结果；凭据一律从 .env 读取，不进代码与日志
    COLLECT_KEYWORD: str = "广东白云学院"
    # 负面探测词：普通搜索结果被官网占据，需用「主体词+负面词」组合才能搜到真实讨论
    COLLECT_PROBE_WORDS: str = "避雷,后悔,吐槽,劝退,差评,坑人,退学,乱收费,投诉,曝光,虚假宣传,强制"
    COLLECT_MAX_PAGES: int = 2
    COLLECT_REQUEST_INTERVAL_SECONDS: float = 3.0
    COLLECT_USER_AGENT: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
    BILIBILI_COOKIE: str = ""
    BAIDU_COOKIE: str = ""

    # 每轮采集最多展开多少个「主体词 + 负面探测词」组合（v1.12）。
    # probe_queries 默认展开为 1 + len(COLLECT_PROBE_WORDS)，乘页数后请求量会被放大
    # （13 个探测词 × 2 页 = 26 次），登录态或风控站点极易被限流，故统一封顶。
    COLLECT_MAX_QUERIES: int = 4

    # ---------- 采集安全加固（v1.21 增量）----------
    # 以下参数的共同目标：在「抓取量」与「不被风控」之间取安全默认值。
    # 固定节奏本身是可识别的机器特征，抖动只增加等待、不缩短间隔。
    COLLECT_REQUEST_JITTER_SECONDS: float = 1.5
    # 单轮请求硬上限（跨查询、跨分页累计）：超限即停，防止风控与配额被一次打满。
    COLLECT_MAX_REQUESTS_PER_RUN: int = 30
    # 命中风控后的冷却分钟数：冷却期内该适配器直接跳过，不再持续撞墙。
    COLLECT_BLOCK_COOLDOWN_MINUTES: int = 30
    # 采集执行并发度：1 = 全平台串行（同一出口 IP 不叠加请求，风控风险最低）。
    COLLECT_MAX_CONCURRENCY: int = 1
    # 到期后随机延迟上限（秒）：避免多个适配器在同一巡检周期同时启动。
    COLLECT_STARTUP_JITTER_SECONDS: int = 60
    # 采集侧粗筛：True 时丢弃「标题与正文都不含任何主体词/别名」的条目；
    # 默认 False 仅统计不丢弃（先观察比例，避免误砍召回）。
    COLLECT_PREFILTER_STRICT: bool = False
    # 是否用「主体词 × 负面词」库驱动生成搜索词；关闭则回落 COLLECT_PROBE_WORDS。
    COLLECT_QUERY_PLANNER_ENABLED: bool = True
    # 搜索词计划缓存秒数：避免每轮查库，词库变更最多延迟这么久生效。
    COLLECT_QUERY_PLANNER_TTL_SECONDS: int = 300

    # ---------- 采集凭据健康探测（v1.31 增量）----------
    # 第三方站点的 Cookie 没有服务端续期接口（必须人工登录浏览器再复制），
    # 因此这里只做「有效性探测 + 失效告警」，明确不做伪造/破解登录态。
    COOKIE_PROBE_ENABLED: bool = True
    # 首次探测延迟（秒）：错开启动期建表/预热，避免和请求链路抢资源。
    COOKIE_PROBE_DELAY_SECONDS: int = 90
    # 轮询间隔（分钟）：默认 6 小时，一天 4 次、每次最多 3 个请求，风控压力可忽略。
    COOKIE_PROBE_INTERVAL_MINUTES: int = 360

    # ---------- 详情页补全（v1.22 增量）----------
    # 搜索结果只给标题/短摘要时，「主体词与负面词不同句」极易漏判；按需进详情页补正文。
    # 默认关闭：会额外消耗请求配额，且第三方站点风控不可控，只在确认需要时开启。
    COLLECT_DETAIL_ENABLED: bool = False
    # 单轮最多补全多少篇正文（从候选里按顺序取，避免把配额打满）
    COLLECT_DETAIL_MAX_PER_RUN: int = 5
    # 详情页请求超时（秒）
    COLLECT_DETAIL_TIMEOUT_SECONDS: float = 10.0
    # 正文短于该字符数才补全（已有足够正文时跳过，省配额）
    COLLECT_DETAIL_MIN_CHARS: int = 60

    # ---------- 多入口扩展（v1.23 增量）----------
    # 同一平台的不同入口（评论区 / 吧内列表 / 话题页）共用 platform_code，
    # 采集管理里仍是一条适配器，靠指标区分入口产出，避免重复抓同一批列表。
    # B站评论区：评论正文的负面密度远高于视频简介/标题
    COLLECT_BILIBILI_COMMENTS_ENABLED: bool = True
    COLLECT_BILIBILI_COMMENT_VIDEOS: int = 3
    COLLECT_BILIBILI_COMMENT_CHARS: int = 1200
    # 贴吧吧内列表：补搜索入口漏掉的吧内主题；列表页无发帖时间，用最后回复时间近似
    COLLECT_TIEBA_BAR_ENABLED: bool = True
    COLLECT_TIEBA_BAR_ITEMS: int = 8
    # 微博话题：#主体词# 话题搜索（与搜索同源，仍需登录态 Cookie）
    COLLECT_WEIBO_TOPIC_ENABLED: bool = True
    # 知乎：只能走搜索引擎发现 + 摘要降级（站内搜索需签名、问答页未登录 403），默认关闭
    COLLECT_ZHIHU_ENABLED: bool = False
    # 单轮展开多少个「site:zhihu.com + 主体词/负面词」查询；每个查询再按下面的源轮询。
    # v1.30：由 2 提到 4——单查询单源只能发现 4~5 个问题，多词多源才有覆盖
    COLLECT_ZHIHU_QUERIES: int = 4
    # 发现源（逗号分隔，按顺序尝试）：m_baidu=百度移动端、pc_baidu=百度PC、sogou=搜狗。
    # v1.30 实测（4 词 × 2 源）：20 个问题、13 条可解析发布时间（单源单查询只有 4~5 条）；
    # 单个源被风控只跳过该源，不熔断整轮，避免一个入口挂掉拖垮整条链路。
    # sogou 默认不启用：实测 200 但卡片正文在 data-* 属性里、拿不到发布时间，入库前会被丢弃。
    COLLECT_ZHIHU_SOURCES: str = "m_baidu,pc_baidu"

    # 采集结果的新鲜度上限（天）：搜索入口普遍会混入多年前旧帖（实测百度能搜出 2022 年
    # 微博、微博综合排序能返回 2013 年内容），直接入库会让「今日新增/趋势」被历史内容污染。
    # 0 表示不限制；仅作用于采集适配器，Excel/CSV 导入的真实历史数据不受影响。
    COLLECT_MAX_AGE_DAYS: int = 180

    # ---------- 微博适配器（v1.12 增量）----------
    # 登录态 Cookie：从浏览器登录 weibo.com 后复制完整 Cookie 串，仅存 backend/.env。
    # 未配置时微博适配器不发起请求，只告警返回空（显式失败，不静默降级为游客态）。
    WEIBO_COOKIE: str = ""
    # 微博搜索接口为移动端容器接口，需移动 UA + Referer；间隔单独放宽到 5s
    WEIBO_REQUEST_INTERVAL_SECONDS: float = 5.0
    # 只收录最近 N 天的微博：微博综合排序会返回十几年前的旧帖（实测有 2013 年内容），
    # 直接入库会让预警与趋势分析被历史噪音污染；0 表示不限制。
    WEIBO_MAX_AGE_DAYS: int = 180

    # ---------- 微信采集适配器（v1.18 增量）----------
    # 只抓公开可见的搜索结果页，不破解签名、不识别验证码、不使用代理池；
    # 命中验证码/登录跳转即熔断本轮并回写 last_status=failed。
    # 通道：public_page（公开页低频抓取，P0 已实现）。official（自有号授权）/ thirdparty
    # （持牌数据源）为预留取值，未实现时适配器只告警返回空，不静默降级。
    WECHAT_PROVIDER: str = "public_page"
    # 可选：浏览器访问搜索页后复制的完整 Cookie。留空为游客态（结果更少、更易触发验证码）。
    WECHAT_COOKIE: str = ""
    # 搜索页对频率极敏感，默认 6s/请求；单轮控制在十余次请求以内
    WECHAT_REQUEST_INTERVAL_SECONDS: float = 6.0
    # 请求间随机抖动上限（秒），避免固定节奏
    WECHAT_REQUEST_JITTER_SECONDS: float = 1.5
    WECHAT_MAX_PAGES: int = 2
    # 是否进文章详情页取正文。实测（2026-10-21）搜狗跳转链 `/link?url=...` 会跳
    # 反爬验证页，且点击时由前端 JS 追加 `k`/`h` 参数——复现该逻辑属于绕过反爬，
    # 故默认关闭，正文降级为搜索结果摘要（匹配与打分仍可用）。
    WECHAT_FETCH_DETAIL: bool = False
    # 单轮最多抓取多少篇正文，防止一次采集把配额打满
    WECHAT_DETAIL_MAX_PER_RUN: int = 8
    # 单轮请求硬上限（含搜索页与详情页）：超限即停止本轮，作为熔断保护
    WECHAT_MAX_REQUESTS_PER_RUN: int = 40

    # ---------- LLM（DeepSeek）----------
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-flash"
    LLM_TIMEOUT_SECONDS: float = 10.0
    LLM_MAX_RETRY: int = 2
    LLM_CIRCUIT_FAIL_THRESHOLD: int = 5
    LLM_CIRCUIT_OPEN_SECONDS: int = 60

    # ---------- 语义检索 ----------
    EMBEDDING_MODEL: str = "BAAI/bge-small-zh-v1.5"
    EMBEDDING_DIM: int = 512
    SEMANTIC_TOPK_MAX: int = 50
    # 是否在启动时探测本地语义模型（sentence-transformers，且要求模型已在本机缓存）。
    # 默认关闭：直接使用零依赖哈希向量，保证离线可用且不引入启动期资源争用；
    # 已预下载 bge-small-zh 并希望使用真语义时置为 true。
    EMBEDDING_PROBE_BGE: bool = False
    EMBEDDING_PROBE_TIMEOUT_SECONDS: float = 30.0

    # ---------- 预警与统计 ----------
    DEFAULT_SILENCE_MINUTES: int = 30
    DASHBOARD_REFRESH_SECONDS: int = 30
    STAT_MATERIALIZE_MINUTES: int = 5

    # ---------- 任务线程池 ----------
    TASK_WORKERS: int = 4

    # ---------- 共享状态（v1.36，RISK-001）----------
    # 留空 = 进程内存储（单机部署，行为与改造前一致）；
    # 配置 redis://host:6379/0 且安装了 redis 包 = 验证码与频率限制走 Redis（多实例可用）。
    # 未安装 redis 或连接失败时自动降级回内存并告警，不阻塞启动。
    REDIS_URL: str = ""

    # ---------- 定时任务可靠性（v1.33）----------
    # 单次 job 超过该秒数视为超时：立即释放调度槽位并记录 timeout 状态。
    # 说明：线程无法被安全强杀，超时的线程会继续跑完；但调度器不再被它占死
    # （`max_instances=1` 下，一个卡住的 job 原本会让该 job 永久停摆且无告警）。
    TASK_JOB_TIMEOUT_SECONDS: int = 300
    # job 异常后的重试次数：只对「抛异常」重试，超时不重试（避免叠加负载）
    TASK_JOB_MAX_RETRY: int = 1

    # ---------- 批量入库的 LLM 复核额度 ----------
    # 一次导入 / 造数 / 采集任务最多对多少条舆情调用 LLM 复核，其余走规则打分。
    # 逐条同步调用 LLM 会让网络密集任务长期占满线程池，进而饿死聚类等 CPU 任务
    # （NFR-004 服务不阻塞 / NFR-012 降级不影响入库）；详情页单条「重新分析」不受此限制。
    # 实测：单次 LLM 复核约 3s，60 条造数逐条调用需 115s，抽样 5 条约 16s。
    INGEST_LLM_MAX_PER_TASK: int = 5

    # ---------- 内容审核分级阈值（v1.27） ----------
    # 判定用的是「不同负面词的权重和」（同一词重复出现不重复计），不是出现次数：
    #   weight ≥ BLOCK  → block（入库但冻结：不计统计、不推预警、必须人工确认）
    #   weight ≥ REVIEW → review（入库并挂起复核：不推预警，人工确认后放行）
    # 可在系统配置 sys_config 覆盖：moderation_block_weight / moderation_review_weight。
    MODERATION_BLOCK_WEIGHT: float = 3.6
    MODERATION_REVIEW_WEIGHT: float = 1.8

    # ---------- 派生属性 ----------
    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"
        )

    @property
    def server_database_url(self) -> str:
        """不带库名，用于首次建库。"""
        return (
            f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/?charset=utf8mb4"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.CORS_ORIGINS.split(",") if item.strip()]

    @property
    def llm_enabled(self) -> bool:
        """未配置 API Key 时自动进入规则模式（见 EDGE-015）。"""
        return bool(self.DEEPSEEK_API_KEY.strip())

    @property
    def upload_temp_dir(self) -> Path:
        path = BACKEND_DIR / "storage" / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def report_dir(self) -> Path:
        path = BACKEND_DIR / "storage" / "reports"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def export_dir(self) -> Path:
        path = BACKEND_DIR / "storage" / "exports"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def font_dir(self) -> Path:
        """PDF 中文字体目录（见 R-17）。"""
        return BACKEND_DIR / "assets" / "fonts"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


def validate_runtime_config() -> None:
    """启动期配置自检（AGENTS.md 硬性约束 #6：密钥与口令不得明文兜底）。

    - dev / local / test：只打印告警，保证本地一键启动；
    - 其他环境：占位密钥或弱口令直接抛 `RuntimeError`，拒绝启动（fail-fast），
      避免「忘记配置 .env 却照常上线」导致 JWT 可被离线伪造。

    由 `app/main.py` 的 lifespan 与运维脚本在启动时调用。
    """
    is_dev = settings.APP_ENV.strip().lower() in DEV_ENVS
    problems: list[str] = []

    secret = settings.SECRET_KEY.strip()
    if secret == DEV_SECRET_KEY_PLACEHOLDER:
        problems.append("SECRET_KEY 仍为开发期占位值")
    elif len(secret) < 32:
        problems.append("SECRET_KEY 长度不足 32 位")

    if settings.DB_PASSWORD.strip() in WEAK_PASSWORDS:
        problems.append("DB_PASSWORD 为弱口令")
    if settings.DEMO_SEED_PASSWORD.strip() in WEAK_PASSWORDS:
        problems.append("DEMO_SEED_PASSWORD 为弱口令")

    if not problems:
        return
    detail = "；".join(problems)
    if is_dev:
        logger.warning(
            f"配置自检告警（{detail}）；当前 APP_ENV={settings.APP_ENV}，仅允许本地开发使用，"
            "部署前请在 backend/.env 覆盖",
            extra={"config_problems": len(problems)},
        )
        return
    raise RuntimeError(
        f"配置自检未通过，拒绝启动：{detail}（APP_ENV={settings.APP_ENV}）。"
        "请在 backend/.env 配置强密钥与强口令后重试。"
    )
