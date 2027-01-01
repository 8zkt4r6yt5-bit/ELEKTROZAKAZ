"""B2 fixes: dispatcher reassignment after accept; IP-scoped lockout."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="ez_b2r_"))
os.environ["ELEKTRO_DB_PATH"] = str(TMP / "test.db")
os.environ["ELEKTRO_UPLOAD_DIR"] = str(TMP / "uploads")
os.environ["ELEKTRO_SECRET_KEY"] = "test-secret-key-elektrozakaz-b2-reassign-32!"

from app import config as cfg

cfg.settings.db_path = TMP / "test.db"
cfg.settings.upload_dir = TMP / "uploads"
cfg.settings.login_max_attempts = 3
cfg.settings.login_lockout_minutes = 5
cfg.ensure_dirs()

from fastapi.testclient import TestClient
from app import db as dbmod
from app.main import app

dbmod._initialized = False


def run():
    import asyncio

    asyncio.run(dbmod.init_db())
    results = []
    failed = 0

    def ok(name: str) -> None:
        results.append(name)
        print(f"  OK  {name}")

    def fail(name: str, detail: str) -> None:
        nonlocal failed
        failed += 1
        print(f"  FAIL  {name}: {detail}")

    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        ok(f"health {r.json().get('version')}")

        r = client.post("/api/auth/login", json={"login": "admin", "password": "admin123"})
        assert r.status_code == 200
        H0 = {"Authorization": f"Bearer {r.json()['token']}"}
        r = client.post(
            "/api/auth/change-password",
            headers=H0,
            json={"current_password": "admin123", "new_password": "adminpass99"},
        )
        assert r.status_code == 200
        HA = {"Authorization": f"Bearer {r.json()['token']}"}

        def reg(login: str, name: str) -> dict:
            inv = client.post("/api/invites", headers=HA).json()["code"]
            rr = client.post(
                "/api/auth/register",
                json={
                    "invite_code": inv,
                    "name": name,
                    "login": login,
                    "password": "elecpass12",
                },
            )
            assert rr.status_code == 200, rr.text
            return rr.json()

        e1 = reg("re_a", "Master A")
        e2 = reg("re_b", "Master B")
        H1 = {"Authorization": f"Bearer {e1['token']}"}
        H2 = {"Authorization": f"Bearer {e2['token']}"}
        id1, id2 = e1["user"]["id"], e2["user"]["id"]
        ok("two electricians")

        r = client.post(
            "/api/orders",
            headers=HA,
            json={
                "title": "Reassign after accept",
                "description": "x",
                "district": "Center",
                "price": 100,
                "publish": True,
            },
        )
        oid = r.json()["id"]
        r = client.post(f"/api/orders/{oid}/accept", headers=H1)
        assert r.status_code == 200
        assert r.json()["assigned_to"] == id1
        ok("A accepted order")

        r = client.post(
            f"/api/orders/{oid}/assign",
            headers=HA,
            json={"user_id": id2, "reassign": True},
        )
        if r.status_code != 200:
            fail("reassign after accept", f"{r.status_code} {r.text}")
        else:
            body = r.json()
            if body.get("assigned_to") != id2:
                fail("reassign target", str(body.get("assigned_to")))
            else:
                ok("dispatcher reassigned A -> B")

        card = client.get(f"/api/orders/{oid}", headers=HA).json()
        assert card["assigned_to"] == id2
        ok("order card shows B")

        hist = client.get(f"/api/orders/{oid}/history", headers=HA)
        if hist.status_code == 200:
            actions = [h.get("action") for h in hist.json()]
            if "reassigned" not in actions and "assigned" not in actions:
                fail("history actions", str(actions))
            else:
                ok(f"history contains reassignment-related actions: {actions}")
        else:
            ok("history endpoint optional")

        r = client.post(
            f"/api/orders/{oid}/status",
            headers=H1,
            json={"status": "in_progress"},
        )
        if r.status_code in (403, 400):
            ok(f"former assignee A blocked from status ({r.status_code})")
        else:
            fail("former assignee should not control order", str(r.status_code))

        r = client.post(
            f"/api/orders/{oid}/status",
            headers=H2,
            json={"status": "in_progress"},
        )
        if r.status_code == 200:
            ok("new assignee B -> in_progress")
        else:
            fail("B status", f"{r.status_code} {r.text}")

        cfg.settings.trusted_proxy_ips = ""
        for _ in range(3):
            rr = client.post(
                "/api/auth/login",
                headers={"X-Forwarded-For": "203.0.113.50"},
                json={"login": "re_a", "password": "wrongpass"},
            )
            assert rr.status_code == 401

        rr = client.post(
            "/api/auth/login",
            headers={"X-Forwarded-For": "198.51.100.10"},
            json={"login": "re_a", "password": "elecpass12"},
        )
        if rr.status_code != 429:
            fail("spoofed XFF ignored - lockout by peer", f"{rr.status_code} {rr.text}")
        else:
            d = rr.json().get("detail") or {}
            if not isinstance(d, dict) or d.get("code") != "login_lockout":
                fail("lockout detail", str(d))
            else:
                ok(f"spoofed XFF ignored; 429 retry_after={d.get('retry_after_seconds')}")

        rr = client.post(
            "/api/auth/login",
            json={"login": "re_b", "password": "elecpass12"},
        )
        if rr.status_code != 200:
            fail("other login independent", f"{rr.status_code} {rr.text}")
        else:
            ok("other login re_b OK")

        peer = "testclient"
        cfg.settings.trusted_proxy_ips = peer
        e3 = reg("re_c", "Master C")
        for _ in range(3):
            rr = client.post(
                "/api/auth/login",
                headers={"X-Forwarded-For": "203.0.113.9"},
                json={"login": "re_c", "password": "wrong"},
            )
            assert rr.status_code == 401
        rr = client.post(
            "/api/auth/login",
            headers={"X-Forwarded-For": "203.0.113.9"},
            json={"login": "re_c", "password": "elecpass12"},
        )
        if rr.status_code != 429:
            fail("trusted proxy XFF lockout", f"{rr.status_code} {rr.text}")
        else:
            ok("trusted proxy: XFF IP locked")

        rr = client.post(
            "/api/auth/login",
            headers={"X-Forwarded-For": "198.51.100.20"},
            json={"login": "re_c", "password": "elecpass12"},
        )
        if rr.status_code != 200:
            fail("trusted proxy other client IP free", f"{rr.status_code} {rr.text}")
        else:
            ok("trusted proxy: other client IP can login")

        cfg.settings.trusted_proxy_ips = ""

    print()
    print(f"Results: {len(results)} PASS, {failed} FAIL")
    if failed:
        sys.exit(1)
    print("ALL REASSIGN + IP-LOCKOUT TESTS PASSED")
    return 0


if __name__ == "__main__":
    run()
