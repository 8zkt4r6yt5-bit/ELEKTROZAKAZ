"""ЭлектроЗаказ 1.1.0-rc1 — entry. Assembles main_impl from text parts."""
from __future__ import annotations

from pathlib import Path

_p = Path(__file__).resolve().parent
_impl = _p / "main_impl.py"
_partdir = _p / "impl_parts"
_N = 12
_EXPECTED = [f"p{j:02d}.txt" for j in range(_N)]


def _assemble_if_needed() -> None:
    if _impl.exists():
        return
    if not _partdir.is_dir():
        raise RuntimeError(
            "app/main_impl.py missing and app/impl_parts/ not found. "
            "Restore full sources from ELEKTROZAKAZ_1.1.0-rc1.zip."
        )
    missing = [name for name in _EXPECTED if not (_partdir / name).is_file()]
    if missing:
        raise RuntimeError(
            "app/main_impl.py missing and incomplete impl_parts: "
            + ", ".join(missing)
            + ". Do not assemble partial main_impl."
        )
    text = "".join((_partdir / name).read_text(encoding="utf-8") for name in _EXPECTED)
    _impl.write_text(text, encoding="utf-8")


_assemble_if_needed()

from .main_impl import app  # noqa: E402
from .main_impl import (  # noqa: E402,F401
    current_user,
    require_admin,
    _order_dict,
    _admin_ids,
)
