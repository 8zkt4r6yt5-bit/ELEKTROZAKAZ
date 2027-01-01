"""ЭлектроЗаказ 1.1.0-rc1 — entry. Assembles main_impl from base64 parts."""
from __future__ import annotations

import base64
from pathlib import Path

_p = Path(__file__).resolve().parent
_impl = _p / "main_impl.py"
_b64dir = _p / "b64"
_EXPECTED = [f"part_{i:02d}.txt" for i in range(7)]


def _assemble_if_needed() -> None:
    if _impl.exists():
        return
    if not _b64dir.is_dir():
        raise RuntimeError(
            "app/main_impl.py missing and app/b64/ directory not found. "
            "Restore full sources from ELEKTROZAKAZ_1.1.0-rc1.zip."
        )
    missing = [name for name in _EXPECTED if not (_b64dir / name).is_file()]
    if missing:
        raise RuntimeError(
            "app/main_impl.py missing and incomplete b64 parts: "
            + ", ".join(missing)
            + ". Do not assemble partial main_impl."
        )
    data = "".join((_b64dir / name).read_text() for name in _EXPECTED)
    raw = base64.b64decode(data)
    _impl.write_bytes(raw)


_assemble_if_needed()

from .main_impl import app  # noqa: E402
from .main_impl import (  # noqa: E402,F401
    current_user,
    require_admin,
    _order_dict,
    _admin_ids,
)
