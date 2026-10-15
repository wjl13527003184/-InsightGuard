"""脚本公共引导：统一把 backend 根目录挂到 `sys.path` 并把标准输出切到 UTF-8。

背景：`scripts/` 下 9 个脚本此前各自复制了同一段引导代码
（`BACKEND_DIR = Path(__file__).resolve().parents[1]` + `sys.path.insert` +
`sys.stdout.reconfigure`），任一处需要调整都要改 9 个文件。

使用方式（脚本首行引导区）：

    from _bootstrap import bootstrap

    bootstrap()            # 或 BACKEND_DIR = bootstrap() 以便后续复用该路径

可导入原因：以 `python scripts/xxx.py` 运行时，Python 会把脚本所在目录
（即本文件所在目录）放在 `sys.path[0]`，因此无需先改路径即可直接导入本模块。
"""

from __future__ import annotations

import sys
from pathlib import Path

#: backend 根目录（本文件位于 backend/scripts/ 下）
BACKEND_DIR: Path = Path(__file__).resolve().parents[1]


def ensure_backend_on_path() -> Path:
    """把 backend 根目录加入 `sys.path`（幂等），返回该目录。"""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    return BACKEND_DIR


def enable_utf8_stdio(*, with_stderr: bool = False) -> None:
    """Windows 控制台默认 GBK，切换到 UTF-8 才能正确输出中文与符号。"""
    streams = [sys.stdout, sys.stderr] if with_stderr else [sys.stdout]
    for stream in streams:
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):  # pragma: no cover - 非标准流时忽略
            pass


def bootstrap(*, with_stderr: bool = False) -> Path:
    """一步完成路径与编码初始化，返回 backend 根目录。"""
    backend_dir = ensure_backend_on_path()
    enable_utf8_stdio(with_stderr=with_stderr)
    return backend_dir
