"""B2/RC1 route extensions: accept, reassign, trusted-proxy helpers."""
from __future__ import annotations
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel

from .config import settings
from . import db, auth
from .ws import hub


class AssignIn(BaseModel):
    user_id: int
    reassign: bool = False


def client_ip(request: Request) -> str:
    peer = ((request.client.host if request.client else "") or "")[:64]
    trusted = {
        p.strip()
        for p in (settings.trusted_proxy_ips or "").split(",")
        if p.strip()
    }
    if peer and peer in trusted:
        xff = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if xff:
            return xff[:64]
    return peer


def register_b2_routes(app, *, current_user, require_admin, _order_dict, _admin_ids):
    @app.post("/api/orders/{oid}/accept")
    async def accept_order(oid: int, user: dict = Depends(current_user)):
        if user["role"] != "electrician":
            raise HTTPException(403, "Принять заказ может только электрик")
        if not user.get("active"):
            raise HTTPException(403, "Аккаунт отключён")
        conn = await db.connect()
        try:
            await conn.execute("BEGIN IMMEDIATE")
            cur = await conn.execute("SELECT * FROM orders WHERE id=?", (oid,))
            row = await cur.fetchone()
            if not row:
                await conn.execute("ROLLBACK")
                raise HTTPException(404)
            if row["status"] in ("done", "cancelled", "draft"):
                await conn.execute("ROLLBACK")
                raise HTTPException(400, "Нельзя принять заказ в этом статусе")
            if row["assigned_to"] is not None:
                await conn.execute("ROLLBACK")
                if int(row["assigned_to"]) == int(user["id"]):
                    raise HTTPException(400, "Вы уже исполнитель этого заказа")
                raise HTTPException(409, "Заказ уже принял другой исполнитель")
            cur = await conn.execute(
                """UPDATE orders SET assigned_to=?, status='assigned', updated_at=datetime('now')
                   WHERE id=? AND assigned_to IS NULL AND status IN ('new','has_responses')""",
                (user["id"], oid),
            )
            if cur.rowcount != 1:
                await conn.execute("ROLLBACK")
                raise HTTPException(409, "Заказ уже принял другой исполнитель")
            cur = await conn.execute(
                "SELECT id FROM responses WHERE order_id=? AND user_id=?", (oid, user["id"]),
            )
            resp = await cur.fetchone()
            if resp:
                await conn.execute("UPDATE responses SET status='accepted' WHERE id=?", (resp["id"],))
            else:
                await conn.execute(
                    "INSERT INTO responses(order_id,user_id,note,status) VALUES(?,?,?,?)",
                    (oid, user["id"], "", "accepted"),
                )
            await conn.execute(
                "UPDATE responses SET status='rejected' WHERE order_id=? AND user_id!=? AND status='pending'",
                (oid, user["id"]),
            )
            await conn.execute(
                "INSERT INTO order_history(order_id,user_id,action,detail) VALUES(?,?,?,?)",
                (oid, user["id"], "accepted", f"user_id={user['id']}"),
            )
            await conn.commit()
        except HTTPException:
            raise
        except Exception as e:
            try:
                await conn.execute("ROLLBACK")
            except Exception:
                pass
            raise HTTPException(500, f"Ошибка принятия: {type(e).__name__}")
        finally:
            await conn.close()
        targets = set(await _admin_ids())
        targets.add(user["id"])
        await hub.send_to(targets, "order_accepted", {"order_id": oid, "user_id": user["id"]})
        await hub.broadcast_all("order_updated", {"order_id": oid})
        row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
        return await _order_dict(row, user)

    @app.post("/api/orders/{oid}/assign")
    async def assign_order_b2(oid: int, body: AssignIn, user: dict = Depends(require_admin)):
        conn = await db.connect()
        prev_assignee = None
        try:
            await conn.execute("BEGIN IMMEDIATE")
            cur = await conn.execute("SELECT * FROM orders WHERE id=?", (oid,))
            row = await cur.fetchone()
            if not row:
                await conn.execute("ROLLBACK")
                raise HTTPException(404)
            if row["status"] in ("done", "cancelled", "draft"):
                await conn.execute("ROLLBACK")
                raise HTTPException(400, "Нельзя назначить в этом статусе")
            prev_assignee = int(row["assigned_to"]) if row["assigned_to"] is not None else None
            if prev_assignee is not None and prev_assignee == int(body.user_id):
                await conn.execute("ROLLBACK")
                raise HTTPException(400, "Этот электрик уже назначен на заказ")
            if prev_assignee is not None and not body.reassign:
                await conn.execute("ROLLBACK")
                raise HTTPException(409, "Заказ уже назначен. Для смены исполнителя передайте reassign=true")
            cur = await conn.execute("SELECT * FROM users WHERE id=?", (body.user_id,))
            cand = await cur.fetchone()
            if not cand or cand["role"] != "electrician" or not cand["active"]:
                await conn.execute("ROLLBACK")
                raise HTTPException(400, "Кандидат неактивен или не электрик")
            if prev_assignee is None:
                new_status = "assigned"
                cur = await conn.execute(
                    """UPDATE orders SET assigned_to=?, status=?, updated_at=datetime('now')
                       WHERE id=? AND assigned_to IS NULL AND status NOT IN ('done','cancelled','draft')""",
                    (body.user_id, new_status, oid),
                )
            else:
                new_status = row["status"] if row["status"] in ("in_progress", "awaiting_confirm") else "assigned"
                cur = await conn.execute(
                    """UPDATE orders SET assigned_to=?, status=?, updated_at=datetime('now')
                       WHERE id=? AND assigned_to=? AND status NOT IN ('done','cancelled','draft')""",
                    (body.user_id, new_status, oid, prev_assignee),
                )
            if cur.rowcount != 1:
                await conn.execute("ROLLBACK")
                raise HTTPException(409, "Конфликт назначения")
            cur = await conn.execute("SELECT id FROM responses WHERE order_id=? AND user_id=?", (oid, body.user_id))
            resp = await cur.fetchone()
            if resp:
                await conn.execute("UPDATE responses SET status='accepted' WHERE id=?", (resp["id"],))
            else:
                await conn.execute(
                    "INSERT INTO responses(order_id,user_id,note,status) VALUES(?,?,?,?)",
                    (oid, body.user_id, "", "accepted"),
                )
            await conn.execute(
                "UPDATE responses SET status='rejected' WHERE order_id=? AND user_id!=? AND status IN ('pending','accepted')",
                (oid, body.user_id),
            )
            action = "reassigned" if prev_assignee is not None else "assigned"
            detail = f"from={prev_assignee};to={body.user_id}" if prev_assignee is not None else f"user_id={body.user_id}"
            await conn.execute(
                "INSERT INTO order_history(order_id,user_id,action,detail) VALUES(?,?,?,?)",
                (oid, user["id"], action, detail),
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
        if prev_assignee is not None:
            targets.add(prev_assignee)
        event = "order_reassigned" if prev_assignee is not None else "order_assigned"
        await hub.send_to(targets, event, {"order_id": oid, "user_id": body.user_id, "from_user_id": prev_assignee})
        await hub.broadcast_all("order_updated", {"order_id": oid})
        row = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
        return await _order_dict(row, user)
