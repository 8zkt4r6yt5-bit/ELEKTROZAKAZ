"""Password hashing, JWT with session_version, rate-limit."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from .config import settings
from . import db

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(plain, hashed)
    except Exception:
        return False


def create_access_token(user: dict, expires_minutes: int | None = None) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.access_token_expire_minutes
    )
    payload = {
        "sub": str(user["id"]),
        "role": user["role"],
        "sv": int(user.get("session_version") or 1),
        "exp": expire,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except JWTError:
        return None


def _lockout_since_str() -> str:
    return (
        datetime.now(timezone.utc) - timedelta(minutes=settings.login_lockout_minutes)
    ).strftime("%Y-%m-%d %H:%M:%S")


async def count_recent_failed_logins(login: str, ip: str = "") -> int:
    """Failed attempts for this login from this IP within the lockout window.

    Lockout is scoped to (login, ip) so a third party cannot lock out a legitimate
    user who authenticates from a different address. Empty IP falls back to
    login-only count (rare: no client address).
    """
    login_s = login.lower().strip()
    since = _lockout_since_str()
    ip_s = (ip or "")[:64]
    if ip_s:
        row = await db.fetchone(
            "SELECT COUNT(*) AS c FROM login_attempts WHERE login=? AND ok=0 AND created_at>=? AND ip=?",
            (login_s, since, ip_s),
        )
    else:
        row = await db.fetchone(
            "SELECT COUNT(*) AS c FROM login_attempts WHERE login=? AND ok=0 AND created_at>=?",
            (login_s, since),
        )
    return int(row["c"]) if row else 0


async def lockout_retry_after_seconds(login: str, ip: str = "") -> int:
    """Seconds until (login, ip) fail count can drop below login_max_attempts."""
    login_s = login.lower().strip()
    since = _lockout_since_str()
    ip_s = (ip or "")[:64]
    if ip_s:
        rows = await db.fetchall(
            """SELECT created_at FROM login_attempts
               WHERE login=? AND ok=0 AND created_at>=? AND ip=?
               ORDER BY created_at DESC
               LIMIT ?""",
            (login_s, since, ip_s, settings.login_max_attempts),
        )
    else:
        rows = await db.fetchall(
            """SELECT created_at FROM login_attempts
               WHERE login=? AND ok=0 AND created_at>=?
               ORDER BY created_at DESC
               LIMIT ?""",
            (login_s, since, settings.login_max_attempts),
        )
    if not rows or len(rows) < settings.login_max_attempts:
        return 0
    oldest_blocking = rows[-1]["created_at"]
    try:
        ts = datetime.strptime(str(oldest_blocking)[:19], "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return max(60, settings.login_lockout_minutes * 60)
    unlock_at = ts + timedelta(minutes=settings.login_lockout_minutes)
    remaining = int((unlock_at - datetime.now(timezone.utc)).total_seconds())
    return max(1, remaining)


def format_retry_message(retry_after_seconds: int) -> str:
    s = max(1, int(retry_after_seconds))
    if s < 60:
        return f"Слишком много неудачных попыток входа. Повторите через {s} с."
    mins = (s + 59) // 60
    return f"Слишком много неудачных попыток входа. Повторите через {mins} мин."


async def record_login_attempt(login: str, ok: bool, ip: str = "") -> None:
    await db.execute(
        "INSERT INTO login_attempts(login, ip, ok) VALUES(?,?,?)",
        (login.lower().strip(), (ip or "")[:64], 1 if ok else 0),
    )


async def get_user_by_login(login: str) -> Optional[dict]:
    row = await db.fetchone("SELECT * FROM users WHERE login=?", (login.lower().strip(),))
    return dict(row) if row else None


async def get_user_by_id(user_id: int) -> Optional[dict]:
    row = await db.fetchone("SELECT * FROM users WHERE id=?", (user_id,))
    return dict(row) if row else None


async def bump_session_version(user_id: int) -> int:
    """Invalidate all existing JWTs for user. Returns new version."""
    await db.execute(
        "UPDATE users SET session_version = session_version + 1, updated_at=datetime('now') WHERE id=?",
        (user_id,),
    )
    u = await get_user_by_id(user_id)
    return int(u["session_version"]) if u else 1


def public_user(u: dict, *, viewer: dict | None = None) -> dict:
    show_phone = False
    if viewer is None:
        show_phone = True
    elif viewer.get("role") == "admin":
        show_phone = True
    elif viewer.get("id") == u.get("id"):
        show_phone = True
    show_login = viewer is None or viewer.get("role") == "admin" or viewer.get("id") == u.get("id")
    return {
        "id": u["id"],
        "role": u["role"],
        "name": u["name"],
        "phone": (u.get("phone") or "") if show_phone else "",
        "login": u["login"] if show_login else "",
        "specialization": u.get("specialization") or "",
        "avatar_path": u.get("avatar_path"),
        "active": bool(u.get("active", 1)),
        "must_change_password": bool(u.get("must_change_password", 0)),
        "created_at": u.get("created_at"),
    }


def sanitize_login(login: str) -> str:
    s = "".join(c for c in login.strip().lower() if c.isprintable() and not c.isspace())
    return s[:64]


def sanitize_phone(phone: str) -> str:
    allowed = set("+0123456789 -()")
    return "".join(c for c in phone.strip() if c in allowed)[:32]
