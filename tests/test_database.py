"""Tests for database schema, constraints, and deterministic seed loading."""
import unittest
import bcrypt
from sqlalchemy import func, inspect
from sqlalchemy.exc import IntegrityError

import load_seed
from db import SessionLocal, engine
from models import Booking, Ledger, Route, Trip, User
from seed_data import DEMO_PASSWORD


class DatabaseAndSeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_seed.load()

    def test_tables_and_columns(self):
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        self.assertEqual(tables, {"users", "routes", "trips", "bookings", "ledger"})

        user_cols = {c["name"] for c in insp.get_columns("users")}
        self.assertEqual(user_cols, {"id", "email", "password_hash", "full_name", "role"})

        route_cols = {c["name"] for c in insp.get_columns("routes")}
        self.assertEqual(route_cols, {"id", "origin", "destination", "distance_km"})

        trip_cols = {c["name"] for c in insp.get_columns("trips")}
        self.assertEqual(
            trip_cols,
            {"id", "route_id", "operator", "departure_at", "bus_type", "fare_inr", "total_seats"},
        )

        booking_cols = {c["name"] for c in insp.get_columns("bookings")}
        self.assertEqual(
            booking_cols,
            {"id", "trip_id", "passenger_id", "seats", "amount_inr", "status", "created_at"},
        )

        ledger_cols = {c["name"] for c in insp.get_columns("ledger")}
        self.assertEqual(ledger_cols, {"id", "booking_id", "entry_type", "amount_inr"})

    def test_seed_counts_and_sums(self):
        with SessionLocal() as db:
            self.assertEqual(db.query(User).count(), 20)
            self.assertEqual(db.query(Route).count(), 10)
            self.assertEqual(db.query(Trip).count(), 50)
            self.assertEqual(db.query(Booking).count(), 110)
            self.assertEqual(db.query(Ledger).count(), 102)

            status_counts = dict(
                db.query(Booking.status, func.count(Booking.id))
                .group_by(Booking.status)
                .all()
            )
            self.assertEqual(
                status_counts,
                {"confirmed": 62, "cancelled": 18, "completed": 16, "held": 14},
            )
            total_amount = db.query(func.sum(Booking.amount_inr)).scalar()
            self.assertEqual(total_amount, 227670)

    def test_bcrypt_password_hashing(self):
        with SessionLocal() as db:
            users = db.query(User).all()
            for u in users:
                self.assertNotEqual(u.password_hash, DEMO_PASSWORD)
                self.assertTrue(u.password_hash.startswith("$2"))
            sample = db.query(User).filter(User.email == "aarav@mail.test").one()
            self.assertTrue(
                bcrypt.checkpw(DEMO_PASSWORD.encode("utf-8"), sample.password_hash.encode("utf-8"))
            )

    def test_foreign_key_and_check_constraints(self):
        with SessionLocal() as db:
            bad_user = User(
                email="bad.role@mail.test",
                password_hash="x",
                full_name="Bad Role",
                role="admin",
            )
            db.add(bad_user)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            bad_booking = Booking(
                trip_id=9999,
                passenger_id=5,
                seats=1,
                amount_inr=100,
                status="held",
                created_at="2026-12-01 09:00:00",
            )
            db.add(bad_booking)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

    def test_relationships(self):
        with SessionLocal() as db:
            trip = db.query(Trip).filter(Trip.id == 1).one()
            self.assertEqual(trip.route.origin, "Bengaluru")
            self.assertEqual(trip.route.destination, "Chennai")
            booking = db.query(Booking).filter(Booking.id == 1).one()
            self.assertEqual(booking.trip.id, booking.trip_id)


if __name__ == "__main__":
    unittest.main()
