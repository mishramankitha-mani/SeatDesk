"""Tests for the five SQL operational reports in sql/reports.sql."""
import unittest

import load_seed
from scripts.run_reports import execute_reports


class SqlReportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_seed.load()
        cls.results = {label.split(":")[0]: (cols, rows) for label, cols, rows in execute_reports()}

    def test_r1_route_booking_performance(self):
        cols, rows = self.results["R1"]
        self.assertEqual(cols, ["origin", "destination", "bookings", "seats", "amount_inr"])
        expected = {
            ("Bengaluru", "Chennai", 6, 24, 16440),
            ("Bengaluru", "Hyderabad", 11, 27, 33070),
            ("Chennai", "Bengaluru", 9, 21, 12230),
            ("Goa", "Mumbai", 16, 38, 37440),
            ("Hyderabad", "Bengaluru", 7, 21, 27900),
            ("Hyderabad", "Pune", 10, 18, 14220),
            ("Mumbai", "Goa", 7, 17, 15450),
            ("Mumbai", "Pune", 10, 29, 9730),
            ("Pune", "Goa", 8, 24, 22100),
            ("Pune", "Mumbai", 8, 21, 6620),
        }
        self.assertEqual(set(rows), expected)

    def test_r2_bus_type_revenue(self):
        cols, rows = self.results["R2"]
        self.assertEqual(cols, ["bus_type", "amount_inr"])
        self.assertEqual(set(rows), {("AC Seater", 67750), ("AC Sleeper", 70000)})

    def test_r3_trips_without_bookings(self):
        cols, rows = self.results["R3"]
        self.assertEqual(cols, ["id", "origin", "destination", "bookings"])
        expected = {
            (13, "Bengaluru", "Hyderabad", 0),
            (17, "Hyderabad", "Bengaluru", 0),
            (20, "Hyderabad", "Bengaluru", 0),
            (50, "Hyderabad", "Pune", 0),
        }
        self.assertEqual(set(rows), expected)

    def test_r4_stale_seat_holds(self):
        cols, rows = self.results["R4"]
        self.assertEqual(cols, ["id", "created_at"])
        ids = [row[0] for row in rows]
        self.assertEqual(ids, [8, 11, 14, 25, 28, 58, 63, 78, 104, 105, 106, 107])
        row_map = dict(rows)
        self.assertEqual(row_map[8], "2026-12-01 08:40:00")
        self.assertEqual(row_map[11], "2026-12-01 08:02:00")
        for _, created_at in rows:
            self.assertLess(created_at, "2026-12-01 08:45:00")

    def test_r5_financial_ledger(self):
        cols, rows = self.results["R5"]
        self.assertEqual(cols, ["entry_type", "entries", "amount_inr"])
        row_map = {r[0]: (r[1], r[2]) for r in rows}
        self.assertEqual(row_map, {"charge": (90, 195670), "refund": (12, 12965)})
        net = row_map["charge"][1] - row_map["refund"][1]
        self.assertEqual(net, 182705)


if __name__ == "__main__":
    unittest.main()
