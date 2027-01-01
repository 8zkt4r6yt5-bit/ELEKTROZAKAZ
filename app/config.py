"""ЭлектроЗаказ 1.1 — configuration."""
from __future__ import annotations
from pathlib import Path
from pydantic_settings import BaseSettings

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "ЭлектроЗаказ"
    version: str = "1.1.0-rc1"
    secret_key: str = "dev-secret-change-in-production-elektrozakaz-32chars"
    host: str = "127.0.0.1"
    port: int = 8765
    db_path: Path = ROOT / "data" / "elektrozakaz.db"
    upload_dir: Path = ROOT / "uploads"
    max_upload_mb: int = 10
    max_image_pixels: int = 25_000_000
    max_image_side: int = 8000
    default_commission_pct: float = 20.0
    access_token_expire_minutes: int = 60 * 24 * 14
    ws_ticket_ttl_seconds: int = 60
    invite_expire_hours: int = 72
    login_max_attempts: int = 30
    login_lockout_minutes: int = 2
    require_secret: bool = False
    # Comma-separated proxy IPs allowed to set X-Forwarded-For (empty = never trust XFF)
    trusted_proxy_ips: str = ""

    class Config:
        env_prefix = "ELEKTRO_"
        env_file = str(ROOT / ".env")
        env_file_encoding = "utf-8"


settings = Settings()


def ensure_dirs() -> None:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    (settings.upload_dir / "orders").mkdir(parents=True, exist_ok=True)
    (settings.upload_dir / "avatars").mkdir(parents=True, exist_ok=True)


def is_weak_secret() -> bool:
    sk = settings.secret_key or ""
    return (
        sk.startswith("dev-secret")
        or len(sk) < 24
        or sk in ("secret", "changeme", "password")
    )


def assert_safe_to_bind() -> None:
    host = (settings.host or "").strip().lower()
    local = host in ("127.0.0.1", "localhost", "::1")
    if (settings.require_secret or not local) and is_weak_secret():
        raise SystemExit(
            "FATAL: ELEKTRO_SECRET_KEY не задан или слишком слабый для host="
            f"{settings.host}. Задайте длинный случайный ключ в .env"
        )
