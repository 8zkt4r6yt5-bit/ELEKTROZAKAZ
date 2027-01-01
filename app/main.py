"""ЭлектроЗаказ 1.1.0-rc1 — entry. Assembles main_impl from split parts when needed."""
from __future__ import annotations

from pathlib import Path

_p = Path(__file__).resolve().parent
_impl = _p / "main_impl.py"
_a = _p / "main_full_a.txt"
_b = _p / "main_full_b.txt"

if not _impl.exists():
    if not (_a.exists() and _b.exists()):
        raise RuntimeError(
            "app/main_impl.py missing and main_full_a.txt/main_full_b.txt not found"
        )
    _impl.write_text(
        _a.read_text(encoding="utf-8") + _b.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

from .main_impl import app  # noqa: E402

# Re-export symbols used by tests / extensions
from .main_impl import (  # noqa: E402,F401
    current_user,
    require_admin,
    _order_dict,
    _admin_ids,
)
