"""Unit tests and seeded checkpoints for algo.py."""
import unittest

from algo import (
    duplicate_bookings,
    merge_sorted,
    pairs_for_budget_hashed,
    pairs_for_budget_nested,
    second_highest_fare,
)
import seed_data


class AlgorithmsToolkitTests(unittest.TestCase):
    def test_merge_sorted_examples_and_stability(self):
        self.assertEqual(
            merge_sorted([360, 540, 1320], [375, 540, 900]),
            [360, 375, 540, 540, 900, 1320],
        )
        self.assertEqual(merge_sorted([], [5]), [5])
        self.assertEqual(merge_sorted([], []), [])
        self.assertEqual(
            merge_sorted([(1, "a"), (2, "a")], [(1, "b"), (2, "b")], key=lambda t: t[0]),
            [(1, "a"), (1, "b"), (2, "a"), (2, "b")],
        )

    def test_second_highest_fare_examples_and_edge_cases(self):
        self.assertEqual(second_highest_fare([920, 700, 920, 690, 700]), 700)
        self.assertIsNone(second_highest_fare([500, 500]))
        self.assertIsNone(second_highest_fare([500]))
        self.assertIsNone(second_highest_fare([]))

    def test_duplicate_bookings_example(self):
        sample = [
            {"passenger_id": 1, "trip_id": 2},
            {"passenger_id": 1, "trip_id": 2},
            {"passenger_id": 1, "trip_id": 2},
            {"passenger_id": 3, "trip_id": 2},
        ]
        self.assertEqual(duplicate_bookings(sample), [(1, 2)])
        self.assertEqual(duplicate_bookings([]), [])

    def test_pair_functions_edge_cases(self):
        self.assertEqual(pairs_for_budget_nested([], 1000), ([], 0))
        self.assertEqual(pairs_for_budget_hashed([], 1000), ([], 0))
        self.assertEqual(pairs_for_budget_nested([100, 200, 300], 999), ([], 3))
        self.assertEqual(pairs_for_budget_hashed([100, 200, 300], 999), ([], 3))
        # Duplicates in fares
        p_nested, c_nested = pairs_for_budget_nested([500, 500, 500], 1000)
        p_hashed, c_hashed = pairs_for_budget_hashed([500, 500, 500], 1000)
        self.assertEqual(p_nested, [(0, 1), (0, 2), (1, 2)])
        self.assertEqual(p_hashed, p_nested)
        self.assertEqual(c_nested, 3)
        self.assertEqual(c_hashed, 3)

    def test_seeded_checkpoints(self):
        data = seed_data.build()
        fares = [t["fare_inr"] for t in data["trips"]]
        self.assertEqual(len(fares), 50)
        self.assertEqual(max(fares), 1530)
        self.assertEqual(second_highest_fare(fares), 1500)
        self.assertEqual(
            duplicate_bookings(data["bookings"]),
            [(6, 15), (15, 48), (18, 47), (20, 43)],
        )

        expected_1000 = [(0, 25), (2, 24), (23, 42), (27, 42)]
        p_n1000, comp_1000 = pairs_for_budget_nested(fares, 1000)
        p_h1000, look_1000 = pairs_for_budget_hashed(fares, 1000)
        self.assertEqual(p_n1000, expected_1000)
        self.assertEqual(p_h1000, expected_1000)
        self.assertEqual(comp_1000, 1225)
        self.assertEqual(look_1000, 50)

        expected_1500 = [
            (0, 34), (2, 33), (17, 29), (20, 30), (20, 43),
            (25, 40), (35, 45), (35, 47), (42, 44), (45, 46), (46, 47),
        ]
        p_n1500, comp_1500 = pairs_for_budget_nested(fares, 1500)
        p_h1500, look_1500 = pairs_for_budget_hashed(fares, 1500)
        self.assertEqual(p_n1500, expected_1500)
        self.assertEqual(p_h1500, expected_1500)
        self.assertEqual(comp_1500, 1225)
        self.assertEqual(look_1500, 50)


if __name__ == "__main__":
    unittest.main()
