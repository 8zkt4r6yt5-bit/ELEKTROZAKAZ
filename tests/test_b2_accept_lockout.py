"""B2: accept-order atomic race + default lockout policy >=30."""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="ez_b2_"))
os.environ["ELEKTRO_DB_PATH"] = str(TMP / "test.db")
os.environ["ELEKTRO_UPLOAD_DIR"] = str(TMP / "uploads")
os.environ["ELEKTRO_SECRET_KEY"] = "test-secret-key-elektrozakaz-b2-accept-32!"

from app import config as cfg

cfg.settings.db_path = TMP / "test.db"
cfg.settings.upload_dir = TMP / "uploads"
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

    if cfg.settings.login_max_attempts < 30:
        fail("login_max_attempts >= 30", str(cfg.settings.login_max_attempts))
    else:
        ok(f"login_max_attempts={cfg.settings.login_max_attempts} (>=30)")
    if cfg.settings.login_lockout_minutes > 5:
        fail("lockout window short", str(cfg.settings.login_lockout_minutes))
    else:
        ok(f"login_lockout_minutes={cfg.settings.login_lockout_minutes}")

    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["version"] == "1.1.0-rc1"
        ok("health 1.1.0-rc1")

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
            r = client.post(
                "/api/auth/register",
                json={
                    "invite_code": inv,
                    "name": name,
                    "login": login,
                    "password": "elecpass12",
                },
            )
            assert r.status_code == 200, r.text
            return r.json()

        e1 = reg("elec_a", "Electrician A")
        e2 = reg("elec_b", "Electrician B")
        H1 = {"Authorization": f"Bearer {e1['token']}"}
        H2 = {"Authorization": f"Bearer {e2['token']}"}
        ok("two electricians registered")

        r = client.post(
            "/api/orders",
            headers=HA,
            json={
                "title": "Accept test",
                "description": "desc",
                "district": "Center",
                "price": 1000,
                "publish": True,
            },
        )
        assert r.status_code == 200
        oid = r.json()["id"]
        ok(f"order published id={oid}")

        r = client.post(f"/api/orders/{oid}/accept", headers=H1)
        if r.status_code != 200:
            fail("single accept", f"{r.status_code} {r.text}")
        else:
            body = r.json()
            if body.get("assigned_to") != e1["user"]["id"] or body.get("status") != "assigned":
                fail("accept assigns self", str(body))
            else:
                ok("single accept -> assigned to electrician A")

        r = client.post(f"/api/orders/{oid}/accept", headers=H2)
        if r.status_code != 409:
            fail("second accept 409", f"{r.status_code} {r.text}")
        else:
            detail = r.json().get("detail", "")
            ok(f"second accept 409: {detail}")

        r = client.post(
            "/api/orders",
            headers=HA,
            json={
                "title": "Race accept",
                "description": "race",
                "district": "Center",
                "price": 500,
                "publish": True,
            },
        )
        oid2 = r.json()["id"]
        barrier = threading.Barrier(2)

        def try_accept(headers: dict) -> int:
            barrier.wait(timeout=5)
            rr = client.post(f"/api/orders/{oid2}/accept", headers=headers)
            return rr.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(try_accept, H1), pool.submit(try_accept, H2)]
            statuses = [f.result() for f in futs]
        n200 = sum(1 for s in statuses if s == 200)
        n409 = sum(1 for s in statuses if s == 409)
        if n200 != 1 or n409 != 1:
            fail("concurrent accept", f"statuses={statuses}")
        else:
            ok("concurrent accept: exactly one 200 and one 409")

        order_after = client.get(f"/api/orders/{oid2}", headers=HA).json()
        assignee = order_after.get("assigned_to")
        if assignee not in (e1["user"]["id"], e2["user"]["id"]):
            fail("after race assignee", str(assignee))
        else:
            ok(f"after race assignee={assignee} status={order_after.get('status')}")

        r = client.post(
            "/api/orders",
            headers=HA,
            json={
                "title": "Admin assign",
                "description": "x",
                "district": "Center",
                "price": 100,
                "publish": True,
            },
        )
        oid3 = r.json()["id"]
        client.post(f"/api/orders/{oid3}/respond", headers=H1, json={"note": "ready"})
        r = client.post(f"/api/orders/{oid3}/assign", headers=HA, json={"user_id": e1["user"]["id"]})
        if r.status_code == 200:
            ok("admin assign still works")
        else:
            fail("admin assign", f"{r.status_code} {r.text}")

        r = client.post(
            "/api/orders",
            headers=HA,
            json={"title": "Admin accept deny", "description": "x", "district": "C", "price": 1, "publish": True},
        )
        oid4 = r.json()["id"]
        r = client.post(f"/api/orders/{oid4}/accept", headers=HA)
        if r.status_code == 403:
            ok("admin accept rejected (403)")
        else:
            fail("admin accept rejected", f"{r.status_code} {r.text}")

    print()
    print(f"Results: {len(results)} PASS, {failed} FAIL")
    if failed:
        sys.exit(1)
    print("ALL B2 ACCEPT/LOCKOUT POLICY TESTS PASSED")
    return 0


if __name__ == "__main__":
    run()
