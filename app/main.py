"""ЭлектроЗаказ 1.1.0-rc1 — entry. Assembles main_impl from base64 parts."""
from __future__ import annotations

import base64
from pathlib import Path

_p = Path(__file__).resolve().parent
_impl = _p / "main_impl.py"
_b64dir = _p / "b64"

if not _impl.exists():
    parts = sorted(_b64dir.glob("part_*.txt"))
    if not parts:
        raise RuntimeError("app/main_impl.py missing and app/b64/part_*.txt not found")
    data = "".join(p.read_text() for p in parts)
    _impl.write_bytes(base64.b64decode(data))

from .main_impl import app  # noqa: E402
from .main_impl import (  # noqa: E402,F401
    current_user,
    require_admin,
    _order_dict,
    _admin_ids,
)
