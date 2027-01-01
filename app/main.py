"""ЭлектроЗаказ 1.1.0-rc1 — entry. Assembles main_impl from split parts when needed."""
from __future__ import annotations

from pathlib import Path

_p = Path(__file__).resolve().parent
_impl = _p / "main_impl.py"
_parts = [_p / f"main_full_p{i}.txt" for i in range(3)]

if not _impl.exists():
    if not all(p.exists() for p in _parts):
        raise RuntimeError(
            "app/main_impl.py missing and main_full_p*.txt not found"
        )
    _impl.write_text(
        "".join(p.read_text(encoding="utf-8") for p in _parts),
        encoding="utf-8",
    )

from .main_impl import app  # noqa: E402

from .main_impl import (  # noqa: E402,F401
    current_user,
    require_admin,
    _order_dict,
    _admin_ids,
)
