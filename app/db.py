"""SQLite schema — per-request connections."""
from __future__ import annotations
import aiosqlite
from .config import settings

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL CHECK(role IN ('admin','electrician')),
    name TEXT NOT NULL,
    phone TEXT,
    login TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    specialization TEXT DEFAULT '',
    avatar_path TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    session_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS invites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    created_by INTEGER NOT NULL REFERENCES users(id),
    used_by INTEGER REFERENCES users(id),
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    district TEXT NOT NULL DEFAULT '',
    address TEXT DEFAULT '',
    price REAL NOT NULL DEFAULT 0,
    commission_pct REAL NOT NULL DEFAULT 20,
    due_at TEXT,
    client_name TEXT DEFAULT '',
    client_phone TEXT DEFAULT '',
    show_client_to_assignee INTEGER NOT NULL DEFAULT 1,
    dispatcher_comment TEXT DEFAULT '',
    special_conditions TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK(status IN (
            'draft','new','has_responses','assigned',
            'in_progress','awaiting_confirm','done','cancelled'
        )),
    created_by INTEGER NOT NULL REFERENCES users(id),
    assigned_to INTEGER REFERENCES users(id),
    published_at TEXT,
    closed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS order_photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    uploaded_by INTEGER REFERENCES users(id),
    kind TEXT NOT NULL DEFAULT 'object' CHECK(kind IN ('object','result')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    note TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','withdrawn','accepted','rejected')),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(order_id, user_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS order_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    detail TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    login TEXT NOT NULL,
    ip TEXT DEFAULT '',
    ok INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ws_tickets (
    ticket TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    session_version INTEGER NOT NULL,
    expires_at REAL NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_messages_order ON messages(order_id);
CREATE INDEX IF NOT EXISTS idx_responses_order ON responses(order_id);
CREATE INDEX IF NOT EXISTS idx_photos_order ON order_photos(order_id);
CREATE INDEX IF NOT EXISTS idx_login_attempts_login ON login_attempts(login, created_at);
CREATE INDEX IF NOT EXISTS idx_ws_tickets_exp ON ws_tickets(expires_at);
"""

_initialized = False


async def connect() -> aiosqlite.Connection:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(str(settings.db_path))
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys=ON")
    await conn.execute("PRAGMA journal_mode=WAL")
    return conn


async def init_db() -> None:
    global _initialized
    if _initialized:
        return
    conn = await connect()
    try:
        await conn.executescript(SCHEMA)
        await conn.commit()
        # migrations
        cols = {r[1] for r in await (await conn.execute("PRAGMA table_info(users)")).fetchall()}
        if "session_version" not in cols:
            await conn.execute(
                "ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 1"
            )
            await conn.commit()
        if "must_change_password" not in cols:
            await conn.execute(
                "ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0"
            )
            await conn.commit()
        # purge old login attempts (>30 days)
        await conn.execute(
            "DELETE FROM login_attempts WHERE created_at < datetime('now', '-30 days')"
        )
        await conn.execute("DELETE FROM ws_tickets WHERE expires_at < ? OR used=1", (__import__("time").time(),))
        await conn.commit()
    finally:
        await conn.close()
    _initialized = True


async def get_db() -> aiosqlite.Connection:
    await init_db()
    return await connect()


async def fetchone(sql: str, params: tuple = ()) -> aiosqlite.Row | None:
    conn = await get_db()
    try:
        cur = await conn.execute(sql, params)
        return await cur.fetchone()
    finally:
        await conn.close()


async def fetchall(sql: str, params: tuple = ()) -> list:
    conn = await get_db()
    try:
        cur = await conn.execute(sql, params)
        return await cur.fetchall()
    finally:
        await conn.close()


async def execute(sql: str, params: tuple = ()) -> int:
    conn = await get_db()
    try:
        cur = await conn.execute(sql, params)
        await conn.commit()
        return cur.lastrowid or 0
    finally:
        await conn.close()
