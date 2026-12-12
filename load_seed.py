"""Deterministic seed data loader for SeatDesk."""
import bcrypt
from sqlalchemy import text

from db import Base, SessionLocal, engine
from models import Booking, Ledger, Route, Trip, User
from seed_data import build


def _reset_postgres_sequences(session):
    """Advance PostgreSQL serial sequences after explicit-ID inserts."""
    if engine.dialect.name != "postgresql":
        return
    for table in ("users", "routes", "trips", "bookings", "ledger"):
        session.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {table}), 1))"
            )
        )


def load():
    """Drop and recreate all tables, then load deterministic seed data."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    data = build()
    demo_pw_bytes = data["demo_password"].encode("utf-8")

    session = SessionLocal()
    try:
        users = [
            User(
                id=u["id"],
                email=u["email"],
                password_hash=bcrypt.hashpw(demo_pw_bytes, bcrypt.gensalt()).decode("utf-8"),
                full_name=u["full_name"],
                role=u["role"],
            )
            for u in data["users"]
        ]
        session.add_all(users)
        session.flush()

        routes = [
            Route(
                id=r["id"],
                origin=r["origin"],
                destination=r["destination"],
                distance_km=r["distance_km"],
            )
            for r in data["routes"]
        ]
        session.add_all(routes)
        session.flush()

        trips = [
            Trip(
                id=t["id"],
                route_id=t["route_id"],
                operator=t["operator"],
                departure_at=t["departure_at"],
                bus_type=t["bus_type"],
                fare_inr=t["fare_inr"],
                total_seats=t["total_seats"],
            )
            for t in data["trips"]
        ]
        session.add_all(trips)
        session.flush()

        bookings = [
            Booking(
                id=b["id"],
                trip_id=b["trip_id"],
                passenger_id=b["passenger_id"],
                seats=b["seats"],
                amount_inr=b["amount_inr"],
                status=b["status"],
                created_at=b["created_at"],
            )
            for b in data["bookings"]
        ]
        session.add_all(bookings)
        session.flush()

        ledger_rows = [
            Ledger(
                booking_id=entry["booking_id"],
                entry_type=entry["entry_type"],
                amount_inr=entry["amount_inr"],
            )
            for entry in data["ledger"]
        ]
        session.add_all(ledger_rows)

        _reset_postgres_sequences(session)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return {
        "users": len(data["users"]),
        "routes": len(data["routes"]),
        "trips": len(data["trips"]),
        "bookings": len(data["bookings"]),
        "ledger": len(data["ledger"]),
    }


if __name__ == "__main__":
    counts = load()
    print(
        f"loaded: users={counts['users']} routes={counts['routes']} "
        f"trips={counts['trips']} bookings={counts['bookings']} "
        f"ledger={counts['ledger']}"
    )
