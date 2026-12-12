"""Tests for Part C2 timetable, C3 AI trip search, and C4 advisory search."""
import math
import unittest
from fastapi.testclient import TestClient

import load_seed
from llm_client import cosine_similarity
from main import app


class AssistantAndTimetableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_seed.load()
        cls.client = TestClient(app)

    def test_route_timetable_checkpoints(self):
        r1 = self.client.get(
            "/routes/1/timetable",
            params={"operator_a": "Coastline Express", "operator_b": "Highway Kings"},
        )
        self.assertEqual(r1.status_code, 200)
        items1 = r1.json()
        self.assertEqual([x["trip_id"] for x in items1], [2, 3, 4, 5])
        self.assertEqual(
            [x["operator"] for x in items1],
            ["Highway Kings", "Coastline Express", "Highway Kings", "Coastline Express"],
        )
        self.assertEqual(
            [x["departure_at"] for x in items1],
            [
                "2026-12-01 18:00:00",
                "2026-12-02 06:15:00",
                "2026-12-02 21:45:00",
                "2026-12-03 10:00:00",
            ],
        )

        # Swapping operators yields identical output
        r2 = self.client.get(
            "/routes/1/timetable",
            params={"operator_a": "Highway Kings", "operator_b": "Coastline Express"},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json(), items1)

        # One unknown operator contributes empty list
        r3 = self.client.get(
            "/routes/1/timetable",
            params={"operator_a": "Highway Kings", "operator_b": "Nobody"},
        )
        self.assertEqual(r3.status_code, 200)
        self.assertEqual([x["trip_id"] for x in r3.json()], [2, 4])

        # Unknown route -> 404
        r404 = self.client.get(
            "/routes/999/timetable",
            params={"operator_a": "Highway Kings", "operator_b": "Coastline Express"},
        )
        self.assertEqual(r404.status_code, 404)

        # Missing required query param -> 422
        r422 = self.client.get("/routes/1/timetable", params={"operator_a": "Highway Kings"})
        self.assertEqual(r422.status_code, 422)

    def test_ai_search_all_seven_checkpoints(self):
        cases = [
            (
                "Pune to Goa under 800",
                200,
                {"origin": "Pune", "destination": "Goa", "max_fare_inr": 800, "bus_type": None},
                2,
                [42, 43],
            ),
            (
                "I need an AC sleeper from Mumbai to Goa below INR 1,200",
                200,
                {"origin": "Mumbai", "destination": "Goa", "max_fare_inr": 1200, "bus_type": "AC Sleeper"},
                0,
                [],
            ),
            (
                "non ac bus Hyderabad to Pune",
                200,
                {"origin": "Hyderabad", "destination": "Pune", "max_fare_inr": None, "bus_type": "Non-AC Seater"},
                2,
                [47, 48],
            ),
            (
                "anything leaving Chennai",
                200,
                {"origin": "Chennai", "destination": None, "max_fare_inr": None, "bus_type": None},
                4,
                [7, 8, 9, 10],
            ),
            (
                "cheap bus to Bengaluru within 600 rupees",
                200,
                {"origin": None, "destination": "Bengaluru", "max_fare_inr": 600, "bus_type": None},
                3,
                [8, 9, 10],
            ),
            ("hello there", 502, None, None, None),
            ("Delhi to Jaipur under 500", 502, None, None, None),
        ]

        for query_text, expected_status, expected_parsed, expected_total, expected_ids in cases:
            res = self.client.post("/ai/search", json={"query": query_text})
            self.assertEqual(res.status_code, expected_status, f"Query failed: {query_text} -> {res.text}")
            if expected_status == 200:
                body = res.json()
                self.assertEqual(body["parsed"], expected_parsed)
                self.assertEqual(body["total"], expected_total)
                self.assertEqual([t["id"] for t in body["trips"]], expected_ids)

    def test_cosine_similarity_unit_checkpoints(self):
        self.assertTrue(math.isclose(cosine_similarity([1, 0], [1, 0]), 1.0, abs_tol=1e-9))
        self.assertTrue(math.isclose(cosine_similarity([1, 0], [0, 1]), 0.0, abs_tol=1e-9))
        self.assertTrue(math.isclose(cosine_similarity([0, 0], [1, 1]), 0.0, abs_tol=1e-9))
        self.assertTrue(math.isclose(cosine_similarity([1, 2, 3], [2, 4, 6]), 1.0, abs_tol=1e-9))
        self.assertTrue(math.isclose(cosine_similarity([1, 1, 0], [1, 0, 1]), 0.5, abs_tol=1e-9))

    def test_advisories_search_checkpoints(self):
        expected_cases = [
            (
                "refund for cancelling a ticket",
                [
                    (1, "Cancellation and refund policy", 0.4042),
                    (3, "Boarding time", 0.3397),
                    (8, "Delayed departure", 0.2981),
                ],
            ),
            (
                "luggage kg allowance",
                [
                    (2, "Luggage allowance", 0.6236),
                    (6, "Rest stops", 0.2722),
                    (3, "Boarding time", 0.2265),
                ],
            ),
            (
                "pay seat hold within minutes",
                [
                    (5, "Seat hold timer", 0.6025),
                    (7, "Child fares", 0.2683),
                    (3, "Boarding time", 0.2631),
                ],
            ),
            (
                "child ticket",
                [
                    (7, "Child fares", 0.4243),
                    (3, "Boarding time", 0.2774),
                    (8, "Delayed departure", 0.1826),
                ],
            ),
        ]

        for q, expected in expected_cases:
            res = self.client.get("/advisories/search", params={"q": q, "top_k": 3})
            self.assertEqual(res.status_code, 200)
            items = res.json()
            self.assertEqual(len(items), 3)
            for item, (exp_id, exp_title, exp_score) in zip(items, expected):
                self.assertEqual(item["id"], exp_id)
                self.assertEqual(item["title"], exp_title)
                self.assertAlmostEqual(item["score"], exp_score, delta=0.0005)

        self.assertEqual(self.client.get("/advisories/search", params={"q": "ab"}).status_code, 422)
        self.assertEqual(self.client.get("/advisories/search", params={"q": "abc", "top_k": 9}).status_code, 422)

    def test_all_16_endpoints_registered(self):
        paths = self.client.get("/openapi.json").json()["paths"]
        expected = {
            ("/health", "get"),
            ("/auth/register", "post"),
            ("/auth/login", "post"),
            ("/auth/me", "get"),
            ("/trips", "get"),
            ("/trips/{trip_id}", "get"),
            ("/bookings", "post"),
            ("/bookings", "get"),
            ("/bookings/{booking_id}/pay", "post"),
            ("/bookings/{booking_id}/status", "patch"),
            ("/bookings/{booking_id}/cancel", "post"),
            ("/operator/summary", "get"),
            ("/operator/release-stale-holds", "post"),
            ("/routes/{route_id}/timetable", "get"),
            ("/ai/search", "post"),
            ("/advisories/search", "get"),
        }
        actual = {(p, m) for p, methods in paths.items() for m in methods}
        self.assertTrue(expected.issubset(actual), f"Missing endpoints: {expected - actual}")


if __name__ == "__main__":
    unittest.main()
