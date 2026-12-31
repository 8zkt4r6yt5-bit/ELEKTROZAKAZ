"""
ЭлектроЗаказ 1.0.10 — FastAPI application.
"""
from __future__ import annotations
import math
import secrets
import time
import uuid
import warnings
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import (
    Depends, FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator

from .config import settings, ensure_dirs, ROOT, assert_safe_to_bind, is_weak_secret
from . import db, auth
from .ws import hub

security = HTTPBearer(auto_error=False)

STATUS_LABELS = {
    "draft": "Черновик",
    "new": "Новый",
    "has_responses": "Есть отклики",
    "assigned": "Назначен мастер",
    "in_progress": "В работе",
    "awaiting_confirm": "Ожидает подтверждения",
    "done": "Выполнен",
    "cancelled": "Отменён",
}

# role -> from_status -> allowed to_statuses
ALLOWED_TRANSITIONS: dict[str, dict[str, set[str]]] = {
    "electrician": {
        "assigned": {"in_progress"},
        "in_progress": {"awaiting_confirm"},
    },
    "admin": {
        "awaiting_confirm": {"done", "cancelled"},
        "assigned": {"cancelled", "in_progress"},
        "in_progress": {"cancelled", "awaiting_confirm"},
        "new": {"cancelled"},
        "has_responses": {"cancelled"},
        "draft": {"cancelled"},
        # reopen only explicit
        "done": set(),
        "cancelled": set(),
    },
}


def process_image(data: bytes) -> tuple[bytes, str]:
    """Validate, strip EXIF, limit size, re-encode. Returns (bytes, ext)."""
    from PIL import Image, ImageFile
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    if len(data) < 12:
        raise ValueError("empty")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            im = Image.open(BytesIO(data))
            im.load()
    except Exception as e:
        raise ValueError(f"decode: {type(e).__name__}") from e
    if im.format not in ("JPEG", "PNG", "WEBP"):
        raise ValueError("format")
    w, h = im.size
    if w > settings.max_image_side or h > settings.max_image_side:
        raise ValueError("dimensions")
    if w * h > settings.max_image_pixels:
        raise ValueError("pixels")
    # strip metadata by re-encoding
    if im.mode not in ("RGB", "L", "RGBA"):
        im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
    out = BytesIO()
    fmt = im.format
    if fmt == "JPEG" or (fmt is None and im.mode == "RGB"):
        if im.mode == "RGBA":
            im = im.convert("RGB")
        im.save(out, format="JPEG", quality=85, optimize=True, exif=b"")
        return out.getvalue(), ".jpg"
    if fmt == "WEBP":
        im.save(out, format="WEBP", quality=85, method=4)
        return out.getvalue(), ".webp"
    im.save(out, format="PNG", optimize=True)
    return out.getvalue(), ".png"


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    if is_weak_secret():
        warnings.warn(
            "ELEKTRO_SECRET_KEY не задан или слаб — только для локального демо.",
            UserWarning,
            stacklevel=1,
        )
    await db.init_db()
    row = await db.fetchone("SELECT id FROM users WHERE role='admin' LIMIT 1")
    if not row:
        await db.execute(
            "INSERT INTO users(role,name,phone,login,password_hash,specialization,must_change_password,session_version) VALUES(?,?,?,?,?,?,?,?)",
            ("admin", "Диспетчер", "", "admin", auth.hash_password("admin123"), "диспетчерская", 1, 1),
        )
    yield


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)
STATIC = ROOT / "static"
UPLOADS = settings.upload_dir


# ---------- models ----------
class LoginIn(BaseModel):
    login: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)


class RegisterIn(BaseModel):
    invite_code: str = Field(min_length=4, max_length=64)
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(default="", max_length=32)
    login: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    specialization: str = Field(default="", max_length=120)

    @field_validator("name", "login")
    @classmethod
    def non_blank(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("пустое значение")
        return s


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=4, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class OrderIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=4000)
    district: str = Field(default="", max_length=120)
    address: str = Field(default="", max_length=300)
    price: float = Field(default=0, ge=0)
    commission_pct: float | None = None
    due_at: str | None = None
    client_name: str = Field(default="", max_length=120)
    client_phone: str = Field(default="", max_length=32)
    dispatcher_comment: str = Field(default="", max_length=2000)
    special_conditions: str = Field(default="", max_length=2000)
    publish: bool = False

    @field_validator("title")
    @classmethod
    def title_strip(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("title required")
        return s

    @field_validator("price")
    @classmethod
    def price_finite(cls, v: float) -> float:
        if not math.isfinite(v) or v < 0:
            raise ValueError("invalid price")
        return float(v)

    @field_validator("commission_pct")
    @classmethod
    def commission_range(cls, v: float | None) -> float | None:
        if v is None:
            return v
        if not math.isfinite(v) or v < 0 or v > 100:
            raise ValueError("commission_pct must be 0..100")
        return float(v)


class ResponseIn(BaseModel):
    note: str = Field(default="", max_length=500)


class AssignIn(BaseModel):
    user_id: int


class StatusIn(BaseModel):
    status: str
    reason: str = Field(default="", max_length=500)


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    order_id: int | None = None


# ---------- auth deps ----------
async def resolve_user_from_token(token: str) -> dict:
    payload = auth.decode_token(token)
    if not payload or "sub" not in payload:
        raise HTTPException(401, "Сессия недействительна")
    user = await auth.get_user_by_id(int(payload["sub"]))
    if not user or not user.get("active"):
        raise HTTPException(401, "Пользователь отключён")
    token_sv = int(payload.get("sv") or 0)
    db_sv = int(user.get("session_version") or 1)
    if token_sv != db_sv:
        raise HTTPException(401, "Сессия отозвана, войдите снова")
    return user


async def current_user(
    request: Request,
    cred: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict:
    if not cred or not cred.credentials:
        raise HTTPException(401, "Требуется авторизация")
    user = await resolve_user_from_token(cred.credentials)
    if user.get("must_change_password"):
        path = request.url.path.rstrip("/")
        allowed = {"/api/auth/me", "/api/auth/change-password", "/api/auth/login", "/api/health"}
        if path not in allowed:
            raise HTTPException(403, "Необходимо сменить первоначальный пароль перед работой с системой")
    return user


async def require_admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Только для диспетчера")
    return user


def _order_number() -> str:
    return datetime.now().strftime("EZ-%Y%m%d-") + secrets.token_hex(2).upper()


async def _hist(order_id: int, user_id: int | None, action: str, detail: str = "") -> None:
    await db.execute(
        "INSERT INTO order_history(order_id,user_id,action,detail) VALUES(?,?,?,?)",
        (order_id, user_id, action, detail[:500]),
    )


async def can_access_order_private(order: dict, viewer: dict) -> bool:
    if viewer["role"] == "admin":
        return True
    if order.get("assigned_to") and order["assigned_to"] == viewer["id"]:
        return True
    return False


async def _admin_ids() -> list[int]:
    rows = await db.fetchall("SELECT id FROM users WHERE role='admin' AND active=1")
    return [r["id"] for r in rows]


async def _order_dict(row, viewer: dict | None = None) -> dict:
    o = dict(row)
    is_admin = viewer and viewer.get("role") == "admin"
    is_assignee = viewer and o.get("assigned_to") == viewer.get("id")
    show_client = bool(is_admin or (is_assignee and o.get("show_client_to_assignee")))
    show_private_comment = bool(is_admin)
    show_special = bool(is_admin)

    photos = []
    if is_admin or is_assignee:
        photos = await db.fetchall(
            "SELECT id, path, kind, created_at FROM order_photos WHERE order_id=? ORDER BY id",
            (o["id"],),
        )

    responses_raw = await db.fetchall(
        """SELECT r.id, r.user_id, r.note, r.status, r.created_at, u.name AS user_name
           FROM responses r JOIN users u ON u.id=r.user_id
           WHERE r.order_id=? ORDER BY r.created_at""",
        (o["id"],),
    )
    responses = []
    for r in responses_raw:
        rd = dict(r)
        # hide notes from other electricians
        if not is_admin and viewer and rd["user_id"] != viewer.get("id"):
            rd["note"] = ""
        responses.append(rd)

    assignee = None
    if o.get("assigned_to"):
        u = await auth.get_user_by_id(o["assigned_to"])
        if u:
            show_phone = is_admin or (viewer and viewer.get("id") == u["id"])
            assignee = {"id": u["id"], "name": u["name"], "phone": (u.get("phone") or "") if show_phone else ""}

    price = float(o.get("price") or 0)
    pct = float(o.get("commission_pct") or settings.default_commission_pct)
    if not math.isfinite(price) or price < 0:
        price = 0.0
    if not math.isfinite(pct) or pct < 0:
        pct = 0.0
    if pct > 100:
        pct = 100.0
    commission = round(price * pct / 100, 2)
    master_pay = round(max(0.0, price - commission), 2)

    return {
        "id": o["id"],
        "number": o["number"],
        "title": o["title"],
        "description": o["description"],
        "district": o["district"],
        "address": o["address"] if show_client else "",
        "price": price,
        "commission_pct": pct,
        "commission_amount": commission,
        "master_pay": master_pay,
        "due_at": o.get("due_at"),
        "client_name": o.get("client_name") if show_client else "",
        "client_phone": o.get("client_phone") if show_client else "",
        "dispatcher_comment": (o.get("dispatcher_comment") or "") if show_private_comment else "",
        "special_conditions": (o.get("special_conditions") or "") if show_special else "",
        "status": o["status"],
        "status_label": STATUS_LABELS.get(o["status"], o["status"]),
        "created_by": o["created_by"],
        "assigned_to": o.get("assigned_to"),
        "assignee": assignee,
        "published_at": o.get("published_at"),
        "created_at": o.get("created_at"),
        "updated_at": o.get("updated_at"),
        "photos": [dict(p) for p in photos],
        "responses": responses,
        "response_count": len([r for r in responses if r["status"] == "pending"]),
    }


# ---------- auth routes ----------
@app.post("/api/auth/login")
async def login(body: LoginIn, request: Request):
    login_s = auth.sanitize_login(body.login)
    fails = await auth.count_recent_failed_logins(login_s)
    if fails >= settings.login_max_attempts:
        raise HTTPException(429, "Слишком много попыток. Подождите 15 минут.")
    user = await auth.get_user_by_login(login_s)
    ip = request.client.host if request.client else ""
    if not user or not auth.verify_password(body.password, user["password_hash"]):
        await auth.record_login_attempt(login_s, False, ip)
        raise HTTPException(401, "Неверный логин или пароль")
    if not user.get("active"):
        raise HTTPException(403, "Аккаунт отключён")
    await auth.record_login_attempt(login_s, True, ip)
    token = auth.create_access_token(user)
    return {"token": token, "user": auth.public_user(user)}


@app.post("/api/auth/register")
async def register(body: RegisterIn):
    code = body.invite_code.strip().upper()
    login_s = auth.sanitize_login(body.login)
    if not login_s or len(login_s) < 3:
        raise HTTPException(400, "Некорректный логин")
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Укажите имя")
    conn = await db.connect()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur = await conn.execute("SELECT * FROM invites WHERE code=? AND used_by IS NULL", (code,))
        inv = await cur.fetchone()
        if not inv:
            await conn.execute("ROLLBACK")
            raise HTTPException(400, "Приглашение недействительно")
        if inv["expires_at"] < datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"):
            await conn.execute("ROLLBACK")
            raise HTTPException(400, "Срок приглашения истёк")
        cur = await conn.execute("SELECT id FROM users WHERE login=?", (login_s,))
        if await cur.fetchone():
            await conn.execute("ROLLBACK")
            raise HTTPException(400, "Логин уже занят")
        cur = await conn.execute(
            "INSERT INTO users(role,name,phone,login,password_hash,specialization,session_version) VALUES(?,?,?,?,?,?,?)",
            ("electrician", name, auth.sanitize_phone(body.phone), login_s,
             auth.hash_password(body.password), body.specialization.strip(), 1),
        )
        uid = cur.lastrowid
        cur2 = await conn.execute(
            "UPDATE invites SET used_by=?, used_at=datetime('now') WHERE id=? AND used_by IS NULL",
            (uid, inv["id"]),
        )
        if cur2.rowcount != 1:
            await conn.execute("ROLLBACK")
            raise HTTPException(409, "Приглашение уже использовано")
        await conn.commit()
    except HTTPException:
        raise
    except Exception as e:
        try:
            await conn.execute("ROLLBACK")
        except Exception:
            pass
        raise HTTPException(400, f"Не удалось зарегистрироваться: {type(e).__name__}")
    finally:
        await conn.close()
    user = await auth.get_user_by_id(uid)
    token = auth.create_access_token(user)
    return {"token": token, "user": auth.public_user(user)}


@app.get("/api/auth/me")
async def me(user: dict = Depends(current_user)):
    return auth.public_user(user)


@app.post("/api/auth/change-password")
async def change_password(body: PasswordChangeIn, user: dict = Depends(current_user)):
    if not auth.verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(400, "Текущий пароль неверен")
    if len(body.new_password) < 8:
        raise HTTPException(400, "Новый пароль не короче 8 символов")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Новый пароль должен отличаться")
    # update password + clear must_change + bump session (invalidate old tokens)
    await db.execute(
        "UPDATE users SET password_hash=?, must_change_password=0, session_version=session_version+1, updated_at=datetime('now') WHERE id=?",
        (auth.hash_password(body.new_password), user["id"]),
    )
    await hub.force_disconnect(user["id"])
    user2 = await auth.get_user_by_id(user["id"])
    # issue NEW token with new session_version
    token = auth.create_access_token(user2)
    return {"ok": True, "token": token, "user": auth.public_user(user2)}


@app.post("/api/auth/ws-ticket")
async def ws_ticket(user: dict = Depends(current_user)):
    if user.get("must_change_password"):
        raise HTTPException(403, "Сначала смените пароль")
    ticket = secrets.token_urlsafe(24)
    exp = time.time() + settings.ws_ticket_ttl_seconds
    await db.execute(
        "INSERT INTO ws_tickets(ticket,user_id,session_version,expires_at,used) VALUES(?,?,?,?,0)",
        (ticket, user["id"], int(user.get("session_version") or 1), exp),
    )
    return {"ticket": ticket, "expires_in": settings.ws_ticket_ttl_seconds}


# ---------- invites ----------
@app.post("/api/invites")
async def create_invite(admin: dict = Depends(require_admin)):
    code = secrets.token_hex(4).upper()
    exp = (datetime.now(timezone.utc) + timedelta(hours=settings.invite_expire_hours)).strftime("%Y-%m-%d %H:%M:%S")
    await db.execute("INSERT INTO invites(code, created_by, expires_at) VALUES(?,?,?)", (code, admin["id"], exp))
    return {"code": code, "expires_at": exp, "link_hint": f"?invite={code}"}


@app.get("/api/invites")
async def list_invites(admin: dict = Depends(require_admin)):
    rows = await db.fetchall(
        "SELECT id, code, expires_at, used_by, used_at, created_at FROM invites ORDER BY id DESC LIMIT 50"
    )
    return [dict(r) for r in rows]


# ---------- users ----------
@app.get("/api/users")
async def list_users(user: dict = Depends(current_user)):
    if user["role"] != "admin":
        rows = await db.fetchall(
            "SELECT id, role, name, specialization, active, created_at FROM users WHERE active=1 ORDER BY name"
        )
        return [{"id": r["id"], "role": r["role"], "name": r["name"], "specialization": r["specialization"] or "",
                 "active": bool(r["active"]), "phone": "", "login": ""} for r in rows]
    rows = await db.fetchall("SELECT * FROM users ORDER BY role, name")
    return [auth.public_user(dict(r), viewer=user) for r in rows]


@app.post("/api/users/{uid}/active")
async def set_user_active(uid: int, payload: dict, admin: dict = Depends(require_admin)):
    active = 1 if payload.get("active") else 0
    u = await auth.get_user_by_id(uid)
    if not u:
        raise HTTPException(404, "Не найден")
    if u["role"] == "admin" and not active:
        # prevent disabling last admin
        cnt = await db.fetchone("SELECT COUNT(*) AS c FROM users WHERE role='admin' AND active=1 AND id!=?", (uid,))
        if not cnt or cnt["c"] < 1:
            raise HTTPException(400, "Нельзя отключить последнего администратора")
        if uid == admin["id"]:
            raise HTTPException(400, "Нельзя отключить самого себя")
    await db.execute("UPDATE users SET active=?, updated_at=datetime('now') WHERE id=?", (active, uid))
    if not active:
        await auth.bump_session_version(uid)
        await hub.force_disconnect(uid)
    return {"ok": True, "active": bool(active)}


# ---------- orders ----------
@app.get("/api/orders")
async def list_orders(status: str | None = None, q: str | None = None, mine: bool = False, user: dict = Depends(current_user)):
    sql = "SELECT * FROM orders WHERE 1=1"
    params: list[Any] = []
    if user["role"] != "admin":
        sql += " AND (status != 'draft' OR created_by=?)"
        params.append(user["id"])
    if mine and user["role"] != "admin":
        sql += " AND assigned_to=?"
        params.append(user["id"])
    if status:
        sql += " AND status=?"
        params.append(status)
    if q:
        sql += " AND (number LIKE ? OR title LIKE ? OR district LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like])
    sql += " ORDER BY COALESCE(published_at, created_at) DESC LIMIT 200"
    rows = await db.fetchall(sql, tuple(params))
    return [await _order_dict(r, user) for r in rows]


@app.get("/api/orders/{oid}")
async def get_order(oid: int, user: dict = Depends(current_user)):
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not row:
        raise HTTPException(404, "Заказ не найден")
    if row["status"] == "draft" and user["role"] != "admin" and row["created_by"] != user["id"]:
        raise HTTPException(404, "Заказ не найден")
    return await _order_dict(row, user)


@app.post("/api/orders")
async def create_order(body: OrderIn, user: dict = Depends(require_admin)):
    num = _order_number()
    pct = body.commission_pct if body.commission_pct is not None else settings.default_commission_pct
    if pct < 0 or pct > 100 or not math.isfinite(pct):
        raise HTTPException(400, "commission_pct 0..100")
    status = "new" if body.publish else "draft"
    published = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if body.publish else None
    oid = await db.execute(
        """INSERT INTO orders(
            number,title,description,district,address,price,commission_pct,due_at,
            client_name,client_phone,dispatcher_comment,special_conditions,status,created_by,published_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (num, body.title.strip(), body.description.strip(), body.district.strip(),
         body.address.strip(), body.price, pct, body.due_at,
         body.client_name.strip(), auth.sanitize_phone(body.client_phone),
         body.dispatcher_comment.strip(), body.special_conditions.strip(),
         status, user["id"], published),
    )
    await _hist(oid, user["id"], "created", status)
    if body.publish:
        await _hist(oid, user["id"], "published")
        await hub.broadcast_all("order_new", {"order_id": oid})
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    return await _order_dict(row, user)


@app.patch("/api/orders/{oid}")
async def update_order(oid: int, body: OrderIn, user: dict = Depends(require_admin)):
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not row:
        raise HTTPException(404)
    if row["status"] in ("done", "cancelled"):
        raise HTTPException(400, "Закрытый заказ нельзя редактировать")
    pct = body.commission_pct if body.commission_pct is not None else row["commission_pct"]
    if pct is None or not math.isfinite(float(pct)) or float(pct) < 0 or float(pct) > 100:
        raise HTTPException(400, "commission_pct 0..100")
    await db.execute(
        """UPDATE orders SET title=?, description=?, district=?, address=?, price=?,
           commission_pct=?, due_at=?, client_name=?, client_phone=?,
           dispatcher_comment=?, special_conditions=?, updated_at=datetime('now') WHERE id=?""",
        (body.title.strip(), body.description.strip(), body.district.strip(), body.address.strip(),
         body.price, float(pct), body.due_at, body.client_name.strip(), auth.sanitize_phone(body.client_phone),
         body.dispatcher_comment.strip(), body.special_conditions.strip(), oid),
    )
    if body.publish and row["status"] == "draft":
        await db.execute(
            "UPDATE orders SET status='new', published_at=datetime('now'), updated_at=datetime('now') WHERE id=?",
            (oid,),
        )
        await _hist(oid, user["id"], "published")
        await hub.broadcast_all("order_new", {"order_id": oid})
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    return await _order_dict(row, user)


@app.post("/api/orders/{oid}/publish")
async def publish_order(oid: int, user: dict = Depends(require_admin)):
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not row:
        raise HTTPException(404)
    if row["status"] != "draft":
        raise HTTPException(400, "Уже опубликован")
    await db.execute(
        "UPDATE orders SET status='new', published_at=datetime('now'), updated_at=datetime('now') WHERE id=?",
        (oid,),
    )
    await _hist(oid, user["id"], "published")
    await hub.broadcast_all("order_new", {"order_id": oid})
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    return await _order_dict(row, user)


@app.post("/api/orders/{oid}/respond")
async def respond_order(oid: int, body: ResponseIn, user: dict = Depends(current_user)):
    if user["role"] != "electrician":
        raise HTTPException(403, "Только электрик может откликаться")
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not row or row["status"] not in ("new", "has_responses"):
        raise HTTPException(400, "Заказ недоступен для отклика")
    existing = await db.fetchone(
        "SELECT id, status FROM responses WHERE order_id=? AND user_id=?", (oid, user["id"]),
    )
    if existing and existing["status"] == "pending":
        raise HTTPException(400, "Вы уже откликнулись")
    if existing:
        await db.execute(
            "UPDATE responses SET status='pending', note=?, created_at=datetime('now') WHERE id=?",
            (body.note.strip(), existing["id"]),
        )
    else:
        await db.execute(
            "INSERT INTO responses(order_id,user_id,note) VALUES(?,?,?)",
            (oid, user["id"], body.note.strip()),
        )
    await db.execute(
        "UPDATE orders SET status='has_responses', updated_at=datetime('now') WHERE id=? AND status IN ('new','has_responses')",
        (oid,),
    )
    # Never store personal response note in shared history (privacy)
    await _hist(oid, user["id"], "responded", "")
    await hub.send_to(await _admin_ids(), "order_response", {"order_id": oid, "user_id": user["id"]})
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    return await _order_dict(row, user)


@app.post("/api/orders/{oid}/withdraw")
async def withdraw_response(oid: int, user: dict = Depends(current_user)):
    await db.execute(
        "UPDATE responses SET status='withdrawn' WHERE order_id=? AND user_id=? AND status='pending'",
        (oid, user["id"]),
    )
    pending = await db.fetchone("SELECT COUNT(*) AS c FROM responses WHERE order_id=? AND status='pending'", (oid,))
    if pending and pending["c"] == 0:
        row = await db.fetchone("SELECT status, assigned_to FROM orders WHERE id=?", (oid,))
        if row and row["status"] == "has_responses" and not row["assigned_to"]:
            await db.execute("UPDATE orders SET status='new', updated_at=datetime('now') WHERE id=?", (oid,))
    await _hist(oid, user["id"], "withdrawn")
    await hub.broadcast_all("order_updated", {"order_id": oid})
    return {"ok": True}


@app.post("/api/orders/{oid}/assign")
async def assign_order(oid: int, body: AssignIn, user: dict = Depends(require_admin)):
    conn = await db.connect()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur = await conn.execute("SELECT * FROM orders WHERE id=?", (oid,))
        row = await cur.fetchone()
        if not row:
            await conn.execute("ROLLBACK")
            raise HTTPException(404)
        if row["assigned_to"]:
            await conn.execute("ROLLBACK")
            raise HTTPException(409, "Заказ уже назначен")
        if row["status"] in ("done", "cancelled", "draft"):
            await conn.execute("ROLLBACK")
            raise HTTPException(400, "Нельзя назначить в этом статусе")
        cur = await conn.execute("SELECT * FROM users WHERE id=?", (body.user_id,))
        cand = await cur.fetchone()
        if not cand or cand["role"] != "electrician" or not cand["active"]:
            await conn.execute("ROLLBACK")
            raise HTTPException(400, "Кандидат неактивен или не электрик")
        cur = await conn.execute(
            "SELECT id FROM responses WHERE order_id=? AND user_id=? AND status='pending'",
            (oid, body.user_id),
        )
        if not await cur.fetchone():
            await conn.execute("ROLLBACK")
            raise HTTPException(400, "Нет активного отклика этого электрика")
        cur = await conn.execute(
            """UPDATE orders SET assigned_to=?, status='assigned', updated_at=datetime('now')
               WHERE id=? AND assigned_to IS NULL AND status NOT IN ('done','cancelled','draft')""",
            (body.user_id, oid),
        )
        if cur.rowcount != 1:
            await conn.execute("ROLLBACK")
            raise HTTPException(409, "Конфликт назначения")
        await conn.execute(
            "UPDATE responses SET status='accepted' WHERE order_id=? AND user_id=?", (oid, body.user_id),
        )
        await conn.execute(
            "UPDATE responses SET status='rejected' WHERE order_id=? AND user_id!=? AND status='pending'",
            (oid, body.user_id),
        )
        await conn.execute(
            "INSERT INTO order_history(order_id,user_id,action,detail) VALUES(?,?,?,?)",
            (oid, user["id"], "assigned", f"user_id={body.user_id}"),
        )
        await conn.commit()
    except HTTPException:
        raise
    except Exception as e:
        try:
            await conn.execute("ROLLBACK")
        except Exception:
            pass
        raise HTTPException(500, f"Ошибка назначения: {type(e).__name__}")
    finally:
        await conn.close()
    targets = set(await _admin_ids())
    targets.add(body.user_id)
    await hub.send_to(targets, "order_assigned", {"order_id": oid, "user_id": body.user_id})
    await hub.broadcast_all("order_updated", {"order_id": oid})
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    return await _order_dict(row, user)


@app.post("/api/orders/{oid}/status")
async def set_status(oid: int, body: StatusIn, user: dict = Depends(current_user)):
    st = body.status
    if st not in STATUS_LABELS:
        raise HTTPException(400, "Неизвестный статус")
    conn = await db.connect()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur = await conn.execute("SELECT * FROM orders WHERE id=?", (oid,))
        row = await cur.fetchone()
        if not row:
            await conn.execute("ROLLBACK")
            raise HTTPException(404)
        cur_st = row["status"]
        role = user["role"]
        allowed = ALLOWED_TRANSITIONS.get(role, {}).get(cur_st, set())
        if st not in allowed:
            await conn.execute("ROLLBACK")
            raise HTTPException(403, f"Переход {cur_st} → {st} запрещён для роли {role}")
        if role == "electrician" and row["assigned_to"] != user["id"]:
            await conn.execute("ROLLBACK")
            raise HTTPException(403, "Это не ваш заказ")
        if st == "done":
            await conn.execute(
                "UPDATE orders SET status=?, closed_at=datetime('now'), updated_at=datetime('now') WHERE id=? AND status=?",
                (st, oid, cur_st),
            )
        else:
            await conn.execute(
                "UPDATE orders SET status=?, updated_at=datetime('now') WHERE id=? AND status=?",
                (st, oid, cur_st),
            )
        # check rowcount via re-read
        cur = await conn.execute("SELECT status FROM orders WHERE id=?", (oid,))
        check = await cur.fetchone()
        if not check or check["status"] != st:
            await conn.execute("ROLLBACK")
            raise HTTPException(409, "Конфликт смены статуса")
        detail = st
        if body.reason:
            detail = f"{st}: {body.reason[:200]}"
        await conn.execute(
            "INSERT INTO order_history(order_id,user_id,action,detail) VALUES(?,?,?,?)",
            (oid, user["id"], "status", detail),
        )
        await conn.commit()
    except HTTPException:
        raise
    except Exception as e:
        try:
            await conn.execute("ROLLBACK")
        except Exception:
            pass
        raise HTTPException(500, str(type(e).__name__))
    finally:
        await conn.close()
    targets = set(await _admin_ids())
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if row and row["assigned_to"]:
        targets.add(row["assigned_to"])
    await hub.send_to(targets, "order_status", {"order_id": oid, "status": st})
    return await _order_dict(row, user)


@app.get("/api/feed")
async def activity_feed(admin: dict = Depends(require_admin)):
    """Recent dispatcher activity, returned in one query for the activity feed."""
    rows = await db.fetchall(
        """SELECT h.id, h.order_id, h.user_id, h.action, h.detail, h.created_at,
                  u.name AS user_name, o.number AS order_number, o.title AS order_title
           FROM order_history h
           JOIN orders o ON o.id=h.order_id
           LEFT JOIN users u ON u.id=h.user_id
           ORDER BY h.id DESC LIMIT 60"""
    )
    return [dict(row) for row in rows]


@app.get("/api/orders/{oid}/history")
async def order_history(oid: int, user: dict = Depends(current_user)):
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not row:
        raise HTTPException(404)
    if user["role"] != "admin" and row["assigned_to"] != user["id"]:
        raise HTTPException(403, "Нет доступа к истории")
    rows = await db.fetchall(
        """SELECT h.*, u.name AS user_name FROM order_history h
           LEFT JOIN users u ON u.id=h.user_id WHERE h.order_id=? ORDER BY h.id""",
        (oid,),
    )
    is_admin = user["role"] == "admin"
    out = []
    for r in rows:
        d = dict(r)
        # Non-admins never see response notes via history (incl. legacy 1.0.8 rows)
        if not is_admin and d.get("action") == "responded":
            d["detail"] = ""
        out.append(d)
    return out


# ---------- photos ----------
@app.post("/api/orders/{oid}/photos")
async def upload_photo(oid: int, kind: str = "object", file: UploadFile = File(...), user: dict = Depends(current_user)):
    row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not row:
        raise HTTPException(404)
    if user["role"] == "electrician" and row["assigned_to"] != user["id"]:
        raise HTTPException(403)
    if user["role"] == "electrician" and kind == "object":
        raise HTTPException(403, "Только диспетчер добавляет фото объекта")
    if kind not in ("object", "result"):
        raise HTTPException(400)
    max_bytes = settings.max_upload_mb * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(400, f"Файл больше {settings.max_upload_mb} МБ")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(400, "Пустой файл")
    try:
        processed, ext = process_image(data)
    except ValueError:
        raise HTTPException(400, "Файл не является допустимым изображением (JPG/PNG/WEBP)")
    name = f"{oid}_{uuid.uuid4().hex[:10]}{ext}"
    dest = UPLOADS / "orders" / name
    dest.write_bytes(processed)
    rel = f"orders/{name}"
    try:
        pid = await db.execute(
            "INSERT INTO order_photos(order_id,path,uploaded_by,kind) VALUES(?,?,?,?)",
            (oid, rel, user["id"], kind),
        )
    except Exception:
        try:
            dest.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    targets = set(await _admin_ids())
    if row["assigned_to"]:
        targets.add(row["assigned_to"])
    await hub.send_to(targets, "order_updated", {"order_id": oid})
    return {"id": pid, "path": rel, "kind": kind}


@app.get("/api/files/{subdir}/{filename}")
async def get_file(subdir: str, filename: str, user: dict = Depends(current_user)):
    if subdir not in ("orders",):
        raise HTTPException(404, "Каталог недоступен")
    if "/" in filename or "\\" in filename or ".." in filename or filename.startswith("."):
        raise HTTPException(403, "Недопустимое имя файла")
    base = (UPLOADS / subdir).resolve()
    path = (base / filename).resolve()
    try:
        path.relative_to(base)
    except ValueError:
        raise HTTPException(403)
    if not path.is_file():
        raise HTTPException(404)
    rel = f"orders/{filename}"
    photo = await db.fetchone("SELECT * FROM order_photos WHERE path=?", (rel,))
    if not photo:
        raise HTTPException(404)
    order = await db.fetchone("SELECT * FROM orders WHERE id=?", (photo["order_id"],))
    if not order or not await can_access_order_private(dict(order), user):
        raise HTTPException(403, "Нет доступа к файлу")
    return FileResponse(path)


# ---------- messages ----------
@app.get("/api/messages")
async def list_messages(order_id: int | None = None, user: dict = Depends(current_user)):
    if order_id is not None:
        order = await db.fetchone("SELECT * FROM orders WHERE id=?", (order_id,))
        if not order:
            raise HTTPException(404)
        if not await can_access_order_private(dict(order), user):
            raise HTTPException(403, "Нет доступа к переписке заказа")
        rows = await db.fetchall(
            """SELECT m.*, u.name AS user_name, u.role AS user_role FROM messages m
               JOIN users u ON u.id=m.user_id WHERE m.order_id=? ORDER BY m.id LIMIT 500""",
            (order_id,),
        )
    else:
        rows = await db.fetchall(
            """SELECT m.*, u.name AS user_name, u.role AS user_role FROM messages m
               JOIN users u ON u.id=m.user_id WHERE m.order_id IS NULL ORDER BY m.id DESC LIMIT 100"""
        )
        rows = list(reversed(rows))
    return [dict(r) for r in rows]


@app.post("/api/messages")
async def post_message(body: MessageIn, user: dict = Depends(current_user)):
    if body.order_id is not None:
        order = await db.fetchone("SELECT * FROM orders WHERE id=?", (body.order_id,))
        if not order:
            raise HTTPException(404)
        if not await can_access_order_private(dict(order), user):
            raise HTTPException(403, "Нет доступа к переписке заказа")
        targets = await _admin_ids()
        if order["assigned_to"]:
            targets = list(set(targets) | {order["assigned_to"]})
    else:
        rows = await db.fetchall("SELECT id FROM users WHERE active=1")
        targets = [r["id"] for r in rows]
    mid = await db.execute(
        "INSERT INTO messages(order_id,user_id,body) VALUES(?,?,?)",
        (body.order_id, user["id"], body.body.strip()),
    )
    row = await db.fetchone(
        """SELECT m.*, u.name AS user_name, u.role AS user_role FROM messages m
           JOIN users u ON u.id=m.user_id WHERE m.id=?""",
        (mid,),
    )
    data = dict(row)
    await hub.send_to(targets, "message", data)
    return data


@app.get("/api/stats")
async def stats(admin: dict = Depends(require_admin)):
    async def cnt(status: str | None = None) -> int:
        if status:
            r = await db.fetchone("SELECT COUNT(*) AS c FROM orders WHERE status=?", (status,))
        else:
            r = await db.fetchone("SELECT COUNT(*) AS c FROM orders")
        return int(r["c"]) if r else 0
    active_el = await db.fetchone("SELECT COUNT(*) AS c FROM users WHERE role='electrician' AND active=1")
    return {
        "total": await cnt(),
        "new": await cnt("new") + await cnt("has_responses"),
        "in_progress": await cnt("assigned") + await cnt("in_progress") + await cnt("awaiting_confirm"),
        "done": await cnt("done"),
        "cancelled": await cnt("cancelled"),
        "electricians_active": int(active_el["c"]) if active_el else 0,
    }


# ---------- websocket (ticket-based) ----------
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, ticket: str = ""):
    if not ticket:
        await ws.close(code=4401)
        return
    # Atomic: SELECT + mark used in one IMMEDIATE transaction
    conn = await db.connect()
    uid = None
    ticket_sv = None
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur = await conn.execute("SELECT * FROM ws_tickets WHERE ticket=?", (ticket,))
        row = await cur.fetchone()
        now = time.time()
        if not row or row["used"] or float(row["expires_at"]) < now:
            await conn.execute("ROLLBACK")
            await ws.close(code=4401)
            return
        cur = await conn.execute(
            "UPDATE ws_tickets SET used=1 WHERE ticket=? AND used=0 AND expires_at>=?",
            (ticket, now),
        )
        if cur.rowcount != 1:
            await conn.execute("ROLLBACK")
            await ws.close(code=4401)
            return
        uid = int(row["user_id"])
        ticket_sv = int(row["session_version"])
        await conn.commit()
    except Exception:
        try:
            await conn.execute("ROLLBACK")
        except Exception:
            pass
        await ws.close(code=4401)
        return
    finally:
        await conn.close()

    async def _user_ws_allowed(u: dict | None) -> bool:
        if not u or not u.get("active"):
            return False
        if u.get("must_change_password"):
            return False
        if int(u.get("session_version") or 1) != ticket_sv:
            return False
        return True

    user = await auth.get_user_by_id(uid)
    if not await _user_ws_allowed(user):
        # session mismatch / inactive before accept-register
        code = 4403 if (user and not user.get("active")) or (user and user.get("must_change_password")) else 4401
        await ws.close(code=code)
        return

    # Test hooks: controllable pause between first auth check and hub registration
    # threading.Event so tests outside the ASGI loop can coordinate
    from . import ws_hooks
    import asyncio as _asyncio
    if ws_hooks.entered_before_connect is not None:
        ws_hooks.entered_before_connect.set()
    if ws_hooks.pause_before_connect is not None:
        await _asyncio.to_thread(ws_hooks.pause_before_connect.wait)

    await hub.connect(uid, ws)

    if ws_hooks.entered_after_connect is not None:
        ws_hooks.entered_after_connect.set()
    if ws_hooks.pause_after_connect is not None:
        await _asyncio.to_thread(ws_hooks.pause_after_connect.wait)

    # Re-check after registration (TOCTOU: disable / session bump while connecting)
    user2 = await auth.get_user_by_id(uid)
    if not await _user_ws_allowed(user2):
        await hub.disconnect(uid, ws)
        try:
            await ws.close(code=4403)
        except Exception:
            pass
        return

    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect(uid, ws)


@app.get("/api/health")
async def health():
    return {"app": settings.app_name, "version": settings.version, "ok": True}


app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
async def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


def run():
    import sys
    import uvicorn
    # Windows consoles may use legacy code pages; banner output must not block startup.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ensure_dirs()
    assert_safe_to_bind()
    print(f"\n  {settings.app_name} v{settings.version}")
    print(f"  → http://{settings.host}:{settings.port}\n")
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=False)


if __name__ == "__main__":
    run()
