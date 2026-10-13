"""语义向量服务（FR-027 / R-04 / EDGE-020）。

向量来源有两条路径，运行期由后台探测决定并记录在 `yuqing_analysis.embedding_model`：
  1. `BAAI/bge-small-zh-v1.5`（需安装 sentence-transformers 且模型已在本机缓存）——真语义；
  2. `hashing-bigram-v1`——纯 Python 字符二元组 + 词级哈希向量，零依赖、离线可用，作为兜底。

关键设计（冒烟验证暴露的问题修复）：
  - **请求路径绝不触发模型加载**：模型探测只在服务启动的后台线程执行（`probe_model`），
    未就绪期间统一使用哈希向量，避免首个请求被 torch/模型加载阻塞；
  - 探测使用 `local_files_only=True`，绝不联网下载权重；
  - 向量按 `embedding_model` 隔离，模型切换后缓存与检索只使用同一模型的向量，避免混算。
"""

from __future__ import annotations

import hashlib
import threading
import time
from typing import Any, Iterable

import numpy as np
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.models.keyword import MonitorSubject
from app.models.post import YuqingAnalysis, YuqingPost

logger = get_logger(__name__)

MODEL_BGE = settings.EMBEDDING_MODEL
MODEL_HASH = "hashing-bigram-v1"
DIM = settings.EMBEDDING_DIM

# ---------------------------------------------------------------- 模型探测状态

_probe_lock = threading.Lock()
_probe_state = "pending"          # pending / loading / ready / unavailable
_probe_reason = ""
_bge_model: Any = None

# ---------------------------------------------------------------- 向量缓存

_cache_lock = threading.Lock()
_vector_cache: dict[int, np.ndarray] = {}
_cache_model = ""
_cache_loaded_at = 0.0
CACHE_TTL_SECONDS = 300


def _model_name() -> str:
    """当前实际生效的向量模型名。"""
    return MODEL_BGE if _bge_model is not None else MODEL_HASH


def active_model_name() -> str:
    return _model_name()


def current_dim() -> int:
    return DIM


def _load_bge() -> Any:
    """请求路径专用：只返回已就绪模型，绝不触发加载（避免阻塞请求线程）。"""
    return _bge_model


def _mark_unavailable(reason: str) -> None:
    global _probe_state, _probe_reason
    with _probe_lock:
        if _probe_state in {"ready"}:
            return
        _probe_state = "unavailable"
        _probe_reason = reason
    logger.warning("语义向量降级为哈希向量", extra={"reason": reason, "model": MODEL_BGE})


def probe_model() -> str:
    """探测本地语义模型（仅由启动期的后台线程调用，不参与任何请求路径）。"""
    global _bge_model, _probe_state, _probe_reason
    with _probe_lock:
        if _probe_state != "loading":
            return _model_name()

    model: Any = None
    error = ""
    try:
        from sentence_transformers import SentenceTransformer

        # local_files_only：只使用本机缓存，避免联网下载导致长时间阻塞
        model = SentenceTransformer(MODEL_BGE, local_files_only=True)
    except Exception as exc:  # noqa: BLE001 - 可选依赖缺失或未缓存属预期
        error = f"{type(exc).__name__}: {str(exc)[:180]}"

    with _probe_lock:
        if model is not None:
            _bge_model = model
            _probe_state = "ready"
            _probe_reason = ""
            logger.info("本地语义模型已就绪", extra={"model": MODEL_BGE})
        elif _probe_state != "unavailable":
            _probe_state = "unavailable"
            _probe_reason = error
            logger.warning(
                "本地语义模型不可用，已降级为哈希向量（安装 sentence-transformers 并预先缓存模型后可启用）",
                extra={"model": MODEL_BGE, "reason": error},
            )
    return _model_name()


def warm_up(timeout: float | None = None) -> str:
    """启动期预热：默认不探测（使用哈希向量），显式开启时带看门狗超时。

    看门狗可确保「模型加载过久」不会拖住后续任何请求（超时即判定不可用）。
    """
    global _probe_state
    wait_seconds = float(timeout if timeout is not None else settings.EMBEDDING_PROBE_TIMEOUT_SECONDS)

    if not settings.EMBEDDING_PROBE_BGE:
        _mark_unavailable(
            "未启用本地语义模型探测（EMBEDDING_PROBE_BGE=false），当前使用零依赖哈希向量"
        )
        return MODEL_HASH

    with _probe_lock:
        if _probe_state == "pending":
            _probe_state = "loading"

    worker = threading.Thread(target=probe_model, name="embedding-probe", daemon=True)
    worker.start()
    worker.join(wait_seconds)
    if worker.is_alive():
        _mark_unavailable(f"本地语义模型加载超过 {wait_seconds:.0f}s 未完成，本次运行使用哈希向量兜底")
    return _model_name()


def probe_state() -> str:
    return _probe_state


# ---------------------------------------------------------------- 向量生成


def _hash_vector(text: str, dim: int = DIM) -> np.ndarray:
    """字符二元组 + 词级哈希向量：对中文无需外部模型，离线可用且结果稳定。"""
    vector = np.zeros(dim, dtype=np.float32)
    if not text:
        return vector
    normalized = "".join(ch for ch in text if not ch.isspace())
    grams: Iterable[str] = (normalized[i:i + 2] for i in range(max(1, len(normalized) - 1)))
    for gram in grams:
        digest = hashlib.md5(gram.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "little") % dim
        vector[index] += 1.0 if digest[4] % 2 == 0 else -1.0

    from app.services.matcher import segment

    for word, _, _ in segment(text[:2000]):
        if len(word) < 2:
            continue
        digest = hashlib.md5(word.encode("utf-8")).digest()
        vector[int.from_bytes(digest[:4], "little") % dim] += 1.0

    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 0 else vector


def encode(texts: list[str]) -> np.ndarray:
    """批量编码为 (n, DIM) 的归一化 float32 矩阵；模型未就绪时自动使用哈希向量。"""
    if not texts:
        return np.zeros((0, DIM), dtype=np.float32)
    model = _load_bge()
    if model is not None:
        try:
            matrix = np.asarray(
                model.encode(texts, normalize_embeddings=True, show_progress_bar=False),
                dtype=np.float32,
            )
            if matrix.ndim != 2 or matrix.shape[1] == 0:
                raise ValueError("模型返回维度异常")
            if matrix.shape[1] != DIM:
                # 模型维度与配置不一致时裁剪/补零，保证列宽统一
                fixed = np.zeros((matrix.shape[0], DIM), dtype=np.float32)
                width = min(DIM, matrix.shape[1])
                fixed[:, :width] = matrix[:, :width]
                norms = np.linalg.norm(fixed, axis=1, keepdims=True)
                norms[norms == 0] = 1.0
                return fixed / norms
            return matrix
        except Exception as exc:  # noqa: BLE001
            logger.warning("语义模型编码失败，本次降级为哈希向量", extra={"reason": str(exc)[:160]})
    return np.vstack([_hash_vector(text) for text in texts])


def pack(vector: np.ndarray) -> bytes:
    return np.asarray(vector, dtype=np.float32).tobytes()


def unpack(blob: bytes | None) -> np.ndarray | None:
    if not blob:
        return None
    try:
        array = np.frombuffer(blob, dtype=np.float32)
        return array if array.size else None
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- 缓存


def invalidate() -> None:
    global _cache_loaded_at, _cache_model
    with _cache_lock:
        _vector_cache.clear()
        _cache_loaded_at = 0.0
        _cache_model = ""


def _ensure_cache(db: Session) -> dict[int, np.ndarray]:
    """加载与当前模型一致的向量（模型切换后自动重载）。"""
    global _cache_loaded_at, _cache_model
    model_name = _model_name()
    now_ts = time.time()
    with _cache_lock:
        fresh = (
            _vector_cache
            and _cache_model == model_name
            and now_ts - _cache_loaded_at < CACHE_TTL_SECONDS
        )
        if fresh:
            return _vector_cache

    rows = db.execute(
        select(YuqingAnalysis.post_id, YuqingAnalysis.embedding)
        .join(YuqingPost, YuqingPost.id == YuqingAnalysis.post_id)
        .where(
            YuqingAnalysis.embedding.isnot(None),
            YuqingAnalysis.embedding_model == model_name,
            YuqingAnalysis.deleted_at.is_(None),
            YuqingPost.deleted_at.is_(None),
        )
        .limit(200000)
    ).all()
    cache: dict[int, np.ndarray] = {}
    for post_id, blob in rows:
        vector = unpack(blob)
        if vector is not None:
            cache[int(post_id)] = vector
    with _cache_lock:
        _vector_cache.clear()
        _vector_cache.update(cache)
        _cache_loaded_at = now_ts
        _cache_model = model_name
    logger.info("向量缓存已加载", extra={"vectors": len(cache), "model": model_name})
    return cache


def _needs_embedding_condition():
    """缺少向量或向量来自其它模型的行均需（重新）生成。"""
    return or_(YuqingAnalysis.embedding.is_(None), YuqingAnalysis.embedding_model != _model_name())


# ---------------------------------------------------------------- 落库


def ensure_embeddings(db: Session, *, limit: int = 500, only_missing: bool = True) -> dict[str, Any]:
    """为需要向量化的舆情补齐 embedding（供后台任务调用）。"""
    stmt = (
        select(YuqingAnalysis, YuqingPost)
        .join(YuqingPost, YuqingPost.id == YuqingAnalysis.post_id)
        .where(YuqingAnalysis.deleted_at.is_(None), YuqingPost.deleted_at.is_(None))
        .order_by(YuqingAnalysis.id.desc())
        .limit(limit)
    )
    if only_missing:
        stmt = stmt.where(_needs_embedding_condition())
    rows = db.execute(stmt).all()
    if not rows:
        return {"updated": 0, "model": _model_name()}

    texts = [
        f"{post.title} {analysis.negative_summary or ''} {post.content[:400]}"
        for analysis, post in rows
    ]
    matrix = encode(texts)
    model_name = _model_name()
    for index, (analysis, _post) in enumerate(rows):
        analysis.embedding = pack(matrix[index])
        analysis.embedding_model = model_name
    db.flush()
    invalidate()
    return {"updated": len(rows), "model": model_name}


def embed_one(db: Session, analysis: YuqingAnalysis, post: YuqingPost) -> None:
    text = f"{post.title} {analysis.negative_summary or ''} {post.content[:400]}"
    analysis.embedding = pack(encode([text])[0])
    analysis.embedding_model = _model_name()
    invalidate()


def embed_post(db: Session, post_id: int) -> dict[str, Any]:
    """为单条舆情生成/刷新语义向量（FR-027）。

    校验职责一并收口到 service：舆情不存在或已软删除 → 404；尚未完成分析 → 409。
    原先这三段（取舆情 + 取分析 + 调用 embed_one）散在路由 `POST /posts/{id}/embedding` 中。
    """
    from app.core import errors as E

    post = db.get(YuqingPost, post_id)
    if post is None or post.deleted_at is not None:
        raise E.not_found("舆情不存在")
    analysis = db.execute(
        select(YuqingAnalysis).where(YuqingAnalysis.post_id == post_id)
    ).scalar_one_or_none()
    if analysis is None:
        raise E.conflict("该舆情尚未完成分析，无法生成向量")
    embed_one(db, analysis, post)
    db.flush()
    return {"postId": post_id, "embeddingModel": analysis.embedding_model}


def pending_count(db: Session) -> int:
    return int(
        db.execute(
            select(func.count())
            .select_from(YuqingAnalysis)
            .where(YuqingAnalysis.deleted_at.is_(None), _needs_embedding_condition())
        ).scalar_one()
    )


# ---------------------------------------------------------------- 检索


def semantic_search(
    db: Session,
    query: str,
    *,
    top_k: int = 20,
    filters: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """余弦相似度检索；返回按相似度倒序的结果。"""
    from app.services import post_service

    query = (query or "").strip()
    if not query:
        return []
    top_k = min(max(1, top_k), settings.SEMANTIC_TOPK_MAX)

    cache = _ensure_cache(db)
    if not cache:
        return []

    query_vector = encode([query])[0]
    ids = list(cache.keys())
    matrix = np.vstack([cache[post_id] for post_id in ids])
    if matrix.shape[1] != query_vector.shape[0]:
        return []
    scores = matrix @ query_vector

    allowed_rows = db.execute(
        post_service.build_query(filters or {})
        .with_only_columns(YuqingPost.id)
        .where(YuqingPost.id.in_(ids))
    ).all()
    allowed = {int(row[0]) for row in allowed_rows}
    if allowed:
        mask = np.array([post_id in allowed for post_id in ids])
        scores = np.where(mask, scores, -1.0)

    order = np.argsort(-scores)[:top_k]
    top_ids = [ids[int(index)] for index in order if scores[int(index)] > 0]
    if not top_ids:
        return []

    index_of = {post_id: position for position, post_id in enumerate(ids)}
    score_map = {post_id: float(scores[index_of[post_id]]) for post_id in top_ids}
    rows = db.execute(
        select(YuqingPost, YuqingAnalysis, MonitorSubject.word)
        .outerjoin(YuqingAnalysis, YuqingAnalysis.post_id == YuqingPost.id)
        .outerjoin(MonitorSubject, MonitorSubject.id == YuqingPost.subject_id)
        .where(YuqingPost.id.in_(top_ids))
    ).all()
    by_id = {post.id: (post, analysis, subject_word) for post, analysis, subject_word in rows}

    results: list[dict[str, Any]] = []
    for post_id in top_ids:
        payload = by_id.get(post_id)
        if payload is None:
            continue
        post, analysis, subject_word = payload
        item = post_service.row_to_dict(post, analysis, None, subject_word)
        item["similarity"] = round(score_map.get(post_id, 0.0), 4)
        item["matchedTerms"] = []
        results.append(item)
    return results


def status(db: Session) -> dict[str, Any]:
    model = _model_name()
    return {
        "model": model,
        "preferredModel": MODEL_BGE,
        "dim": DIM,
        "bgeAvailable": _bge_model is not None,
        "probeState": _probe_state,
        "probeReason": _probe_reason,
        "pendingCount": pending_count(db),
        "cachedVectors": len(_vector_cache),
        "cacheModel": _cache_model,
        "note": (
            f"当前使用本地语义模型 {MODEL_BGE}"
            if _bge_model is not None
            else "当前使用零依赖哈希向量兜底（未安装 sentence-transformers 或模型未在本机缓存）"
        ),
    }
