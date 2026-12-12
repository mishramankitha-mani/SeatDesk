"""Comprehensive Part B API tests including W01-W28, boundaries, CORS, and OpenAPI."""
import unittest
from fastapi.testclient import TestClient

import load_seed
from db import SessionLocal
from main import app
from models import Booking, Trip
from scripts.verify_walkthrough import run_walkthrough
from seed_data import DEMO_PASSWORD


class ApiWalkthroughAndBoundaryTests(unittest.TestCase):
    def test_full_w01_to_w28_walkthrough(self):
        logs = run_walkthrough()
        self.assertGreaterEqual(len(logs), 28)

    def test_refund_and_stale_hold_boundaries(self):
        load_seed.load()
        client = TestClient(app)

        ops_tok = client.post(
            "/auth/login",
            json={"email": "ops.manager@seatdesk.test", "password": DEMO_PASSWORD},
        ).json()["access_token"]
        aarav_tok = client.post(
            "/auth/login",
            json={"email": "aarav@mail.test", "password": DEMO_PASSWORD},
        ).json()["access_token"]

        # Release initial 12 stale holds first
        r_init = client.post(
            "/operator/release-stale-holds",
            headers={"Authorization": f"Bearer {ops_tok}"},
        )
        self.assertEqual(r_init.json()["released"], 12)

        with SessionLocal() as db:
            # Create synthetic trips at exact 24h, 12h, and 11h59m from DESK_NOW (2026-12-01 09:00:00)
            t24 = Trip(
                route_id=1,
                operator="Coastline Express",
                departure_at="2026-12-02 09:00:00",
                bus_type="AC Seater",
                fare_inr=1000,
                total_seats=40,
            )
            t12 = Trip(
                route_id=1,
                operator="Coastline Express",
                departure_at="2026-12-01 21:00:00",
                bus_type="AC Seater",
                fare_inr=1000,
                total_seats=40,
            )
            t11 = Trip(
                route_id=1,
                operator="Coastline Express",
                departure_at="2026-12-01 20:59:59",
                bus_type="AC Seater",
                fare_inr=1000,
                total_seats=40,
            )
            db.add_all([t24, t12, t11])
            db.flush()

            b24 = Booking(
                trip_id=t24.id, passenger_id=5, seats=1, amount_inr=1000,
                status="confirmed", created_at="2026-12-01 09:00:00",
            )
            b12 = Booking(
                trip_id=t12.id, passenger_id=5, seats=1, amount_inr=1000,
                status="confirmed", created_at="2026-12-01 09:00:00",
            )
            b11 = Booking(
                trip_id=t11.id, passenger_id=5, seats=1, amount_inr=1000,
                status="confirmed", created_at="2026-12-01 09:00:00",
            )
            # Stale hold boundaries: exactly 15 min (08:45:00) vs 15m01s (08:44:59)
            b_exact15 = Booking(
                trip_id=t24.id, passenger_id=5, seats=1, amount_inr=1000,
                status="held", created_at="2026-12-01 08:45:00",
            )
            b_over15 = Booking(
                trip_id=t24.id, passenger_id=5, seats=1, amount_inr=1000,
                status="held", created_at="2026-12-01 08:44:59",
            )
            db.add_all([b24, b12, b11, b_exact15, b_over15])
            db.commit()
            ids = (b24.id, b12.id, b11.id, b_exact15.id, b_over15.id)

        b24_id, b12_id, b11_id, exact15_id, over15_id = ids

        c24 = client.post(f"/bookings/{b24_id}/cancel", headers={"Authorization": f"Bearer {aarav_tok}"})
        c12 = client.post(f"/bookings/{b12_id}/cancel", headers={"Authorization": f"Bearer {aarav_tok}"})
        c11 = client.post(f"/bookings/{b11_id}/cancel", headers={"Authorization": f"Bearer {aarav_tok}"})
        self.assertEqual(c24.json()["refund_inr"], 900)
        self.assertEqual(c12.json()["refund_inr"], 500)
        self.assertEqual(c11.json()["refund_inr"], 0)

        r_stale = client.post(
            "/operator/release-stale-holds",
            headers={"Authorization": f"Bearer {ops_tok}"},
        )
        self.assertEqual(r_stale.status_code, 200)
        self.assertEqual(r_stale.json()["booking_ids"], [over15_id])
        self.assertNotIn(exact15_id, r_stale.json()["booking_ids"])

    def test_swagger_docs_and_openapi(self):
        client = TestClient(app)
        self.assertEqual(client.get("/docs").status_code, 200)
        paths = client.get("/openapi.json").json()["paths"]
        for expected in (
            "/health",
            "/auth/register",
            "/auth/login",
            "/auth/me",
            "/trips",
            "/trips/{trip_id}",
            "/bookings",
            "/bookings/{booking_id}/pay",
            "/bookings/{booking_id}/status",
            "/bookings/{booking_id}/cancel",
            "/operator/summary",
            "/operator/release-stale-holds",
        ):
            self.assertIn(expected, paths)


if __name__ == "__main__":
    unittest.main()
