"""登录验证码服务（FR-001 / v1.20 增量）。

服务端生成 PNG 图形验证码，答案只留在服务端；登录时一次性校验：

- 有效期由 `CAPTCHA_TTL_SECONDS` 控制（默认 120 秒），过期必须重新获取；
- 校验通过后立即作废（一次性），同一 `captchaId` 不可重复使用；
- 单张验证码错误次数达到 `CAPTCHA_MAX_VERIFY_ATTEMPTS` 即作废，防止暴力枚举；
- 获取接口按「IP」与「账号」两个维度做分钟级频率限制；
- `CAPTCHA_ENABLED=false` 时接口返回 `enabled=false`，登录不校验，供测试与应急停用。

存储已从模块内字典迁到 `app.core.state`：默认仍是进程内，配置 `REDIS_URL`
即切到 Redis，多实例部署时 A 实例生成的验证码可在 B 实例校验（RISK-001）。
"""

from __future__ import annotations

import base64
import hmac
import io
import random
import time
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.core import errors as E
from app.core.config import settings
from app.core.logging import get_logger
from app.core.state import backend_name, get_store

logger = get_logger(__name__)

#: 排除 0/O/1/I/L 等易混淆字符，统一大写以减少输入歧义
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"

#: 进程内最多保留的验证码数量，超出后按过期时间淘汰，避免被刷接口撑爆内存
_MAX_STORE = 5000

#: 频率限制窗口（秒）
_WINDOW_SECONDS = 60

#: 优先使用的字体（验证码只含 ASCII，不需要中文字体）
_FONT_CANDIDATES = (
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/consolab.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)


#: 存储键前缀（Redis 后端下用于按前缀统计）
_KEY_PREFIX = "captcha:"

#: 存储层在业务有效期之外多留的秒数：让「已过期」能被判定并返回 40006，
#: 而不是因为键被删掉退化成「已失效」（40005）
_GRACE_SECONDS = 60


def _key(captcha_id: str) -> str:
    return f"{_KEY_PREFIX}{captcha_id}"


def _encode(code: str, attempts: int, expire_at: float) -> str:
    return f"{code}|{attempts}|{expire_at:.3f}"


def _decode(raw: str) -> tuple[str, int, float]:
    code, attempts, expire_at = raw.split("|", 2)
    return code, int(attempts), float(expire_at)


def _save(captcha_id: str, code: str, attempts: int, expire_at: float) -> None:
    ttl = max(0.1, expire_at - time.time() + _GRACE_SECONDS)
    get_store().set(_key(captcha_id), _encode(code, attempts, expire_at), ttl)


# ---------------------------------------------------------------- 渲染


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in _FONT_CANDIDATES:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:  # pragma: no cover - 字体损坏等极端情况
                continue
    try:  # Pillow >= 10.1 支持按尺寸加载内置字体
        return ImageFont.load_default(size=size)
    except TypeError:  # pragma: no cover - 兼容旧版 Pillow
        return ImageFont.load_default()


def _random_code() -> str:
    rnd = random.SystemRandom()
    length = max(3, settings.CAPTCHA_LENGTH)
    return "".join(rnd.choice(_ALPHABET) for _ in range(length))


def render_png(code: str) -> str:
    """把验证码渲染为 PNG data URI；明文仅存在于服务端与图片像素中。"""
    width = max(80, settings.CAPTCHA_IMAGE_WIDTH)
    height = max(30, settings.CAPTCHA_IMAGE_HEIGHT)
    rnd = random.SystemRandom()

    image = Image.new("RGB", (width, height), (247, 249, 253))
    draw = ImageDraw.Draw(image)

    # 背景干扰线（先画，字符覆盖其上，保证可读性）
    for _ in range(4):
        left = (rnd.randint(0, width // 6), rnd.randint(0, height))
        right = (rnd.randint(width - width // 6, width), rnd.randint(0, height))
        draw.line(
            [left, right],
            fill=(rnd.randint(150, 205), rnd.randint(150, 205), rnd.randint(170, 220)),
            width=1,
        )

    font_size = int(height * 0.66)
    font = _load_font(font_size)
    step = width / (len(code) + 1)
    for index, char in enumerate(code):
        # 按字符实际外框裁剪后再旋转，避免固定画布导致的偏移与挤压
        bbox = font.getbbox(char)
        char_width = max(1, bbox[2] - bbox[0])
        char_height = max(1, bbox[3] - bbox[1])
        layer = Image.new("RGBA", (char_width + 10, char_height + 10), (255, 255, 255, 0))
        ImageDraw.Draw(layer).text(
            (5 - bbox[0], 5 - bbox[1]),
            char,
            font=font,
            fill=(rnd.randint(10, 90), rnd.randint(10, 90), rnd.randint(60, 150), 255),
        )
        layer = layer.rotate(rnd.randint(-24, 24), expand=True, resample=Image.BICUBIC)
        offset_x = int(step * (index + 1) - layer.width / 2)
        offset_y = int((height - layer.height) / 2) + rnd.randint(-2, 2)
        image.paste(layer, (offset_x, max(0, offset_y)), layer)

    # 前景噪点
    for _ in range(width * height // 22):
        x = rnd.randint(0, width - 1)
        y = rnd.randint(0, height - 1)
        gray = rnd.randint(110, 200)
        draw.point((x, y), fill=(gray, gray, gray))

    image = image.filter(ImageFilter.SMOOTH)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


# ---------------------------------------------------------------- 内部工具


def _check_rate(key: str, limit: int, message: str) -> None:
    allowed, _ = get_store().window_hit(key, limit, _WINDOW_SECONDS)
    if not allowed:
        raise E.too_many_requests(message)


# ---------------------------------------------------------------- 对外能力


def create(ip: str, username: str | None = None) -> dict:
    """生成验证码。返回 `{enabled, captchaId, image, expiresIn, maxAttempts}`。

    `username` 仅用于「同账号」维度的频率限制，不与验证码绑定（避免改账号后答案失效）。
    """
    if not settings.CAPTCHA_ENABLED:
        return {"enabled": False, "captchaId": "", "image": "", "expiresIn": 0, "maxAttempts": 0}

    now_ts = time.time()
    _check_rate(f"captcha:ip:{ip}", settings.CAPTCHA_IP_LIMIT_PER_MINUTE, "验证码获取过于频繁，请稍后再试")
    account = (username or "").strip().lower()
    if account:
        _check_rate(
            f"captcha:account:{account}",
            settings.CAPTCHA_ACCOUNT_LIMIT_PER_MINUTE,
            "该账号验证码获取过于频繁，请稍后再试",
        )

    code = _random_code()
    captcha_id = uuid.uuid4().hex
    ttl = max(30, settings.CAPTCHA_TTL_SECONDS)
    image = render_png(code)
    _save(captcha_id, code, 0, now_ts + ttl)

    logger.info("验证码已生成", extra={"ip": ip, "username": account or "-", "ttl": ttl})
    return {
        "enabled": True,
        "captchaId": captcha_id,
        "image": image,
        "expiresIn": ttl,
        "maxAttempts": max(1, settings.CAPTCHA_MAX_VERIFY_ATTEMPTS),
    }


def verify(
    captcha_id: str | None,
    code: str | None,
    *,
    ip: str = "-",
    username: str | None = None,
) -> None:
    """校验验证码；不通过时抛 BizError（缺失 / 错误 / 过期 / 失效）。"""
    if not settings.CAPTCHA_ENABLED:
        return

    cid = (captcha_id or "").strip()
    submitted = (code or "").strip().upper()
    if not cid or not submitted:
        raise E.captcha_required()

    raw = get_store().get(_key(cid))
    if raw is None:
        raise E.captcha_invalid("验证码已失效，请重新获取")
    stored_code, attempts, expire_at = _decode(raw)
    if expire_at <= time.time():
        get_store().pop(_key(cid))
        raise E.captcha_expired()
    if not (submitted.isascii() and hmac.compare_digest(stored_code, submitted)):
        attempts += 1
        remaining = max(0, settings.CAPTCHA_MAX_VERIFY_ATTEMPTS - attempts)
        if remaining <= 0:
            get_store().pop(_key(cid))
            raise E.captcha_invalid("验证码错误次数过多，已失效，请重新获取")
        _save(cid, stored_code, attempts, expire_at)
        raise E.captcha_invalid(f"验证码错误，请重新输入（还可尝试 {remaining} 次）")
    # 一次性使用：校验通过即作废，同一 captchaId 无法重放（pop 为原子操作）
    get_store().pop(_key(cid))

    logger.info("验证码校验通过", extra={"ip": ip, "username": (username or "-")})


def reset() -> None:
    """清空验证码与频率窗口（供自动化测试与排障使用）。"""
    get_store().clear()


def peek_code(captcha_id: str) -> str | None:
    """读取某验证码的答案；仅供自动化测试断言，不得接入任何 HTTP 接口。"""
    raw = get_store().get(_key(captcha_id))
    return _decode(raw)[0] if raw else None


def expire(captcha_id: str) -> bool:
    """把某验证码强制置为已过期；仅供自动化测试覆盖过期分支。"""
    raw = get_store().get(_key(captcha_id))
    if raw is None:
        return False
    code, attempts, _ = _decode(raw)
    _save(captcha_id, code, attempts, time.time() - 1)
    return True


def stats() -> dict:
    """运行时统计（未发放答案），供排障与健康检查观察。"""
    return {
        "pending": get_store().count_prefix(_KEY_PREFIX),
        "capacity": _MAX_STORE,
        "enabled": settings.CAPTCHA_ENABLED,
        "backend": backend_name(),
    }
