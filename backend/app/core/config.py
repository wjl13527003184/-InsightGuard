"""全局配置：所有可调参数集中在此，可通过 `.env` 或环境变量覆盖。

对应规约 NFR-018（配置化）与 FR-037/FR-038/FR-039（灵敏度、通道、阈值可配置）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ 目录（config.py -> core -> app -> backend）
BACKEND_DIR = Path(__file__).resolve().parents[2]
# 项目根目录（backend 的上一级）
PROJECT_DIR = BACKEND_DIR.parent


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
    SECRET_KEY: str = "change-me-in-production-yuqingfenxi-2026"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 10080
    LOGIN_MAX_FAIL: int = 5
    LOGIN_LOCK_MINUTES: int = 15
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 10

    # ---------- 导入 / 导出 ----------
    IMPORT_MAX_FILE_MB: int = 20
    IMPORT_MAX_ROWS: int = 100000
    IMPORT_ASYNC_THRESHOLD_ROWS: int = 2000
    EXPORT_MAX_ROWS: int = 200000
    BATCH_MAX_IDS: int = 500

    # ---------- LLM（DeepSeek）----------
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-chat"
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
