"""Execute the full W01-W28 SeatDesk Part B walkthrough using FastAPI TestClient."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

import load_seed
from db import SessionLocal
from main import NOTIFICATIONS_LOG, app
from models import Ledger
from seed_data import DEMO_PASSWORD


def _assert_no_password_hash(obj, step: str) -> None:
    if isinstance(obj, dict):
        assert "password_hash" not in obj, f"{step}: password_hash leaked"
        for v in obj.values():
            _assert_no_password_hash(v, step)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_password_hash(item, step)


def run_walkthrough() -> list[str]:
    """Reset the DB, execute W01-W28 + CORS + tampered JWT, and return log lines."""
    if NOTIFICATIONS_LOG.exists():
        NOTIFICATIONS_LOG.unlink()
    load_seed.load()

    client = TestClient(app)
    logs: list[str] = []

    def login(email: str, password: str = DEMO_PASSWORD) -> str:
        res = client.post("/auth/login", json={"email": email, "password": password})
        assert res.status_code == 200, f"Login failed for {email}: {res.status_code} {res.text}"
        return res.json()["access_token"]

    def auth(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def record(step: str, desc: str, res) -> None:
        body = res.json() if res.headers.get("content-type", "").startswith("application/json") else res.text
        _assert_no_password_hash(body, step)
        if isinstance(body, dict) and "access_token" in body:
            display = {**body, "access_token": "<REDACTED_JWT>"}
        else:
            display = body
        logs.append(f"{step} | {desc} -> {res.status_code} | {display}")

    # W01
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    record("W01", "GET /health", r)

    # W02
    r = client.post("/auth/login", json={"email": "aarav@mail.test", "password": "wrong"})
    assert r.status_code == 401 and r.json() == {"detail": "Wrong email or password"}
    record("W02", "POST /auth/login (aarav wrong password)", r)

    # Sign in primary actors
    aarav_tok = login("aarav@mail.test")
    ops_tok = login("ops.manager@seatdesk.test")
    diya_tok = login("diya@mail.test")
    cond_tok = login("conductor.one@seatdesk.test")
    dev_tok = login("dev@mail.test")
    ishaan_tok = login("ishaan@mail.test")
    rohan_tok = login("rohan@mail.test")
    kabir_tok = login("kabir@mail.test")

    # W03
    r = client.get("/auth/me", headers=auth(aarav_tok))
    assert r.status_code == 200
    assert r.json() == {"id": 5, "email": "aarav@mail.test", "full_name": "Aarav Rao", "role": "passenger"}
    record("W03", "GET /auth/me (aarav)", r)

    # W04
    r = client.get("/auth/me")
    assert r.status_code == 401
    record("W04", "GET /auth/me (no token)", r)

    # W05
    r = client.post(
        "/auth/register",
        json={"email": "new.user@mail.test", "password": "Passw0rd!", "full_name": "New User"},
    )
    assert r.status_code == 201 and "access_token" in r.json() and r.json()["token_type"] == "bearer"
    record("W05", "POST /auth/register (new.user@mail.test)", r)

    # W06
    r = client.post(
        "/auth/register",
        json={"email": "new.user@mail.test", "password": "Passw0rd!", "full_name": "New User"},
    )
    assert r.status_code == 400
    record("W06", "POST /auth/register (duplicate)", r)

    # W07
    r = client.post(
        "/auth/register",
        json={"email": "short@mail.test", "password": "short", "full_name": "Short"},
    )
    assert r.status_code == 422
    record("W07", "POST /auth/register (short password)", r)

    # W08
    r = client.get("/trips")
    assert r.status_code == 200
    assert "x-process-time" in r.headers
    d = r.json()
    assert d["total"] == 40 and d["page"] == 1 and d["limit"] == 10
    assert [x["id"] for x in d["items"]] == [2, 3, 4, 5, 7, 8, 9, 10, 12, 13]
    assert d["items"][0] == {
        "id": 2,
        "origin": "Bengaluru",
        "destination": "Chennai",
        "operator": "Highway Kings",
        "departure_at": "2026-12-01 18:00:00",
        "bus_type": "AC Sleeper",
        "fare_inr": 920,
        "seats_left": 26,
    }
    logs.append(
        f"W08 | GET /trips -> 200 | total={d['total']} ids={[x['id'] for x in d['items']]} "
        f"first={d['items'][0]} X-Process-Time={r.headers['x-process-time']}"
    )

    # W09
    r = client.get("/trips?origin=Pune&destination=Goa")
    assert r.status_code == 200 and r.json()["total"] == 4
    assert [x["id"] for x in r.json()["items"]] == [42, 43, 44, 45]
    logs.append(f"W09 | GET /trips?origin=Pune&destination=Goa -> 200 | total=4 ids={[42, 43, 44, 45]}")

    # W10
    r = client.get("/trips?max_fare=600")
    assert r.status_code == 200 and r.json()["total"] == 12
    assert [x["id"] for x in r.json()["items"]] == [5, 8, 9, 10, 22, 23, 24, 25, 27, 28]
    logs.append(f"W10 | GET /trips?max_fare=600 -> 200 | total=12 ids={[x['id'] for x in r.json()['items']]}")

    # W11
    r = client.get("/trips?origin=pune&destination=goa&max_fare=800")
    assert r.status_code == 200 and r.json()["total"] == 2
    assert [x["id"] for x in r.json()["items"]] == [42, 43]
    logs.append("W11 | GET /trips?origin=pune&destination=goa&max_fare=800 -> 200 | total=2 ids=[42, 43]")

    # W12
    r = client.get("/trips?page=2&limit=15")
    assert r.status_code == 200 and r.json()["total"] == 40
    assert [x["id"] for x in r.json()["items"]] == [20, 22, 23, 24, 25, 27, 28, 29, 30, 32, 33, 34, 35, 37, 38]
    logs.append(f"W12 | GET /trips?page=2&limit=15 -> 200 | total=40 ids={[x['id'] for x in r.json()['items']]}")

    # W13
    r1 = client.get("/trips?max_fare=0")
    r2 = client.get("/trips?limit=51")
    assert r1.status_code == 422 and r2.status_code == 422
    logs.append("W13 | GET /trips?max_fare=0 -> 422; GET /trips?limit=51 -> 422")

    # W14
    r1 = client.get("/trips/22")
    r2 = client.get("/trips/999")
    assert r1.status_code == 200 and r2.status_code == 404
    t22 = r1.json()
    assert t22["origin"] == "Pune" and t22["destination"] == "Mumbai"
    assert t22["departure_at"] == "2026-12-01 18:00:00" and t22["bus_type"] == "AC Seater"
    assert t22["fare_inr"] == 280 and t22["seats_left"] == 35
    logs.append(f"W14 | GET /trips/22 -> 200 {t22}; GET /trips/999 -> 404")

    # W15
    r = client.get("/operator/summary", headers=auth(aarav_tok))
    assert r.status_code == 403
    record("W15", "GET /operator/summary (aarav)", r)

    # W16
    r = client.get("/operator/summary", headers=auth(ops_tok))
    assert r.status_code == 200
    assert r.json() == {
        "revenue_inr": 182705,
        "bookings_by_status": {"confirmed": 62, "cancelled": 18, "held": 14, "completed": 16},
        "busiest_route": "Goa to Mumbai",
        "busiest_route_seats": 38,
    }
    record("W16", "GET /operator/summary (ops.manager)", r)

    # W17
    r1 = client.post("/operator/release-stale-holds", headers=auth(ops_tok))
    assert r1.status_code == 200
    assert r1.json() == {
        "released": 12,
        "booking_ids": [8, 11, 14, 25, 28, 58, 63, 78, 104, 105, 106, 107],
    }
    r2 = client.post("/operator/release-stale-holds", headers=auth(ops_tok))
    assert r2.status_code == 200 and r2.json() == {"released": 0, "booking_ids": []}
    logs.append(f"W17 | POST /operator/release-stale-holds -> {r1.json()}; repeat -> {r2.json()}")

    # W18
    r = client.get("/operator/summary", headers=auth(ops_tok))
    assert r.status_code == 200
    assert r.json() == {
        "revenue_inr": 182705,
        "bookings_by_status": {"confirmed": 62, "cancelled": 30, "held": 2, "completed": 16},
        "busiest_route": "Goa to Mumbai",
        "busiest_route_seats": 34,
    }
    record("W18", "GET /operator/summary (ops.manager)", r)

    # W19
    r = client.post("/bookings", json={"trip_id": 22, "seats": 3}, headers=auth(aarav_tok))
    assert r.status_code == 201
    assert r.json() == {
        "id": 111,
        "trip_id": 22,
        "passenger_id": 5,
        "seats": 3,
        "amount_inr": 840,
        "status": "held",
        "created_at": "2026-12-01 09:00:00",
    }
    assert NOTIFICATIONS_LOG.exists()
    notif_lines = NOTIFICATIONS_LOG.read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("booking 111:") for line in notif_lines)
    r_trip22 = client.get("/trips/22")
    assert r_trip22.json()["seats_left"] == 32
    logs.append(f"W19 | POST /bookings (trip 22, 3 seats, aarav) -> 201 {r.json()}; trip 22 seats_left=32; log={notif_lines[-1]}")

    # W20
    checks_w20 = [
        client.post("/bookings", json={"trip_id": 22, "seats": 0}, headers=auth(aarav_tok)).status_code,
        client.post("/bookings", json={"trip_id": 22, "seats": 7}, headers=auth(aarav_tok)).status_code,
        client.post("/bookings", json={"trip_id": 999, "seats": 1}, headers=auth(aarav_tok)).status_code,
        client.post("/bookings", json={"trip_id": 1, "seats": 1}, headers=auth(aarav_tok)).status_code,
        client.post("/bookings", json={"trip_id": 22, "seats": 1}, headers=auth(ops_tok)).status_code,
        client.post("/bookings", json={"trip_id": 22, "seats": 1}).status_code,
    ]
    assert checks_w20 == [422, 422, 404, 400, 403, 401]
    logs.append(f"W20 | invalid booking statuses -> {checks_w20}")

    # W21
    created_ids = []
    for _ in range(4):
        rb = client.post("/bookings", json={"trip_id": 15, "seats": 6}, headers=auth(aarav_tok))
        assert rb.status_code == 201 and rb.json()["amount_inr"] == 8940
        created_ids.append(rb.json()["id"])
    assert created_ids == [112, 113, 114, 115]
    rt15 = client.get("/trips/15")
    assert rt15.json()["seats_left"] == 0
    r_over = client.post("/bookings", json={"trip_id": 15, "seats": 1}, headers=auth(aarav_tok))
    assert r_over.status_code == 400 and "0" in r_over.json()["detail"]
    logs.append(f"W21 | 4x6 bookings on trip 15 -> ids={created_ids}; seats_left=0; next -> 400 {r_over.json()}")

    # W22
    rp1 = client.post("/bookings/111/pay", headers=auth(diya_tok))
    rp2 = client.post("/bookings/111/pay", headers=auth(aarav_tok))
    rp3 = client.post("/bookings/111/pay", headers=auth(aarav_tok))
    assert rp1.status_code == 403
    assert rp2.status_code == 200 and rp2.json()["status"] == "confirmed"
    assert rp3.status_code == 400
    logs.append(f"W22 | pay 111: diya->403; aarav->200 {rp2.json()['status']}; repeat->400")

    # W23
    r = client.get("/operator/summary", headers=auth(ops_tok))
    assert r.status_code == 200
    assert r.json() == {
        "revenue_inr": 183545,
        "bookings_by_status": {"confirmed": 63, "cancelled": 30, "held": 6, "completed": 16},
        "busiest_route": "Bengaluru to Hyderabad",
        "busiest_route_seats": 47,
    }
    record("W23", "GET /operator/summary (ops.manager)", r)

    # W24
    s1 = client.patch("/bookings/111/status", json={"status": "boarded"}, headers=auth(aarav_tok))
    s2 = client.patch("/bookings/111/status", json={"status": "completed"}, headers=auth(cond_tok))
    s3 = client.patch("/bookings/111/status", json={"status": "held"}, headers=auth(cond_tok))
    s4 = client.patch("/bookings/111/status", json={"status": "boarded"}, headers=auth(cond_tok))
    s5 = client.patch("/bookings/111/status", json={"status": "boarded"}, headers=auth(cond_tok))
    s6 = client.patch("/bookings/111/status", json={"status": "completed"}, headers=auth(cond_tok))
    s7 = client.post("/bookings/111/cancel", headers=auth(aarav_tok))
    assert [s1.status_code, s2.status_code, s3.status_code, s4.status_code, s5.status_code, s6.status_code, s7.status_code] == [
        403, 400, 422, 200, 400, 200, 400
    ]
    assert s4.json()["status"] == "boarded" and s6.json()["status"] == "completed"
    logs.append("W24 | lifecycle 111: aarav->403; skip->400; held->422; boarded->200; repeat->400; completed->200; cancel->400")

    # W25
    c1 = client.post("/bookings/3/cancel", headers=auth(dev_tok))
    c2 = client.post("/bookings/18/cancel", headers=auth(ishaan_tok))
    c3 = client.post("/bookings/1/cancel", headers=auth(rohan_tok))
    c4 = client.post("/bookings/1/cancel", headers=auth(rohan_tok))
    c5 = client.post("/bookings/6/cancel", headers=auth(kabir_tok))
    c6 = client.post("/bookings/2/cancel", headers=auth(rohan_tok))
    assert c1.status_code == 200 and c1.json()["refund_inr"] == 740
    assert c2.status_code == 200 and c2.json()["refund_inr"] == 2034
    assert c3.status_code == 200 and c3.json()["refund_inr"] == 0
    assert c4.status_code == 400
    assert c5.status_code == 200 and c5.json()["refund_inr"] == 0
    assert c6.status_code == 403
    logs.append(
        f"W25 | cancels: b3={c1.json()}, b18={c2.json()}, b1={c3.json()}, b1_repeat={c4.status_code}, "
        f"b6={c5.json()}, b2_rohan={c6.status_code}"
    )

    # W26
    r = client.get("/bookings?status=held", headers=auth(ops_tok))
    assert r.status_code == 200 and r.json()["total"] == 5
    assert [b["id"] for b in r.json()["items"]] == [38, 112, 113, 114, 115]
    logs.append(f"W26 | GET /bookings?status=held (ops.manager) -> 200 total=5 ids={[b['id'] for b in r.json()['items']]}")

    # W27
    ra = client.get("/bookings", headers=auth(aarav_tok))
    rc = client.get("/bookings", headers=auth(cond_tok))
    ro = client.get("/bookings", headers=auth(ops_tok))
    assert ra.status_code == 200 and ra.json()["total"] == 15
    assert [b["id"] for b in ra.json()["items"]] == [22, 27, 28, 35, 41, 62, 72, 82, 91, 106]
    assert rc.status_code == 403
    assert ro.status_code == 200 and ro.json()["total"] == 115
    logs.append(
        f"W27 | GET /bookings: aarav total=15 ids={[b['id'] for b in ra.json()['items']]}; "
        f"conductor->403; ops total=115"
    )

    # W28
    r = client.get("/operator/summary", headers=auth(ops_tok))
    assert r.status_code == 200
    assert r.json() == {
        "revenue_inr": 180771,
        "bookings_by_status": {"confirmed": 59, "cancelled": 34, "completed": 17, "held": 5},
        "busiest_route": "Bengaluru to Hyderabad",
        "busiest_route_seats": 45,
    }
    record("W28", "GET /operator/summary (ops.manager)", r)

    # Final ledger check
    with SessionLocal() as db:
        total_ledger = db.query(Ledger).count()
        refund_ledger = db.query(Ledger).filter(Ledger.entry_type == "refund").count()
        assert total_ledger == 105 and refund_ledger == 14, f"ledger={total_ledger}, refunds={refund_ledger}"
    logs.append(f"LEDGER | total={total_ledger} refunds={refund_ledger}")

    # CORS preflight checks
    cors_ok = client.options(
        "/bookings",
        headers={"Origin": "http://localhost:5500", "Access-Control-Request-Method": "POST"},
    )
    assert cors_ok.headers.get("access-control-allow-origin") == "http://localhost:5500"
    cors_bad = client.options(
        "/bookings",
        headers={"Origin": "http://evil.test", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in cors_bad.headers
    logs.append(
        f"CORS | localhost:5500 -> {cors_ok.status_code} allow-origin={cors_ok.headers.get('access-control-allow-origin')}; "
        f"evil.test -> {cors_bad.status_code} allow-origin={cors_bad.headers.get('access-control-allow-origin')}"
    )

    # Tampered JWT check
    h, p, s = aarav_tok.split(".")
    tampered = f"{h}.{p[:-1]}{'A' if p[-1] != 'A' else 'B'}.{s}"
    rt = client.get("/auth/me", headers=auth(tampered))
    assert rt.status_code == 401
    logs.append(f"TAMPERED_JWT | GET /auth/me -> {rt.status_code} {rt.json()}")

    return logs


if __name__ == "__main__":
    for line in run_walkthrough():
        print(line)
