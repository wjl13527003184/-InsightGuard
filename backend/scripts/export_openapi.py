"""导出 OpenAPI 规范到 `docs/openapi.json`。

用途：前端类型生成（openapi-typescript）的输入，也是「接口契约」的可评审快照——
路由上通过 `responses={200: {"model": ...}}` 声明的结构会进入这份文件。

用法（在 backend 目录下）：
    python scripts/export_openapi.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

OUT = BACKEND_DIR.parent / "docs" / "openapi.json"


def main() -> int:
    spec = app.openapi()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    schemas = spec.get("components", {}).get("schemas", {})
    print(f"[ok] {OUT}")
    print(f"     paths={len(spec.get('paths', {}))} schemas={len(schemas)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
