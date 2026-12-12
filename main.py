"""SeatDesk FastAPI application."""
from datetime import datetime, timedelta
import logging
from pathlib import Path
import time

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from algo import merge_sorted
from db import get_db
from llm_client import extract_trip_query, search_advisories
from models import Booking, Ledger, Route, Trip, User
from schemas import (
    AISearchRequest,
    AISearchResponse,
    AdvisoryResult,
    BookingCreate,
    BookingOut,
    BookingPage,
    BookingStatusUpdate,
    CancelResponse,
    HealthResponse,
    LoginRequest,
    OperatorSummary,
    RegisterRequest,
    ReleaseStaleHoldsResponse,
    TimetableItem,
    TokenResponse,
    TripOut,
    TripPage,
    UserOut,
)
from security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from seed_data import DESK_NOW, FMT

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("seatdesk.api")

NOTIFICATIONS_LOG = Path(__file__).resolve().parent / "notifications.log"

app = FastAPI(title="SeatDesk API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_timing_middleware(request: Request, call_next):
    """Measure request processing duration, attach X-Process-Time, and log safely."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    response.headers["X-Process-Time"] = f"{elapsed:.6f}"
    logger.info("%s %s -> %s (%.4fs)", request.method, request.url.path, response.status_code, elapsed)
    return response


def hours_until(departure_at: str, now: str) -> float:
    """Return hours from `now` until `departure_at` using YYYY-MM-DD HH:MM:SS strings."""
    return (datetime.strptime(departure_at, FMT) - datetime.strptime(now, FMT)).total_seconds() / 3600


def _write_booking_notification(booking_id: int, trip_id: int, seats: int, amount_inr: int) -> None:
    """Append a single booking notification line after response is returned."""
    line = (
        f"booking {booking_id}: trip={trip_id} seats={seats} "
        f"amount_inr={amount_inr} created_at={DESK_NOW}\n"
    )
    with NOTIFICATIONS_LOG.open("a", encoding="utf-8") as fh:
        fh.write(line)


def _begin_write_transaction(db: Session) -> None:
    """Start an atomic write lock transaction on SQLite."""
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        if db.in_transaction():
            db.commit()
        db.execute(text("BEGIN IMMEDIATE"))


def _trip_to_out(trip: Trip, route: Route, seats_used: int) -> TripOut:
    return TripOut(
        id=trip.id,
        origin=route.origin,
        destination=route.destination,
        operator=trip.operator,
        departure_at=trip.departure_at,
        bus_type=trip.bus_type,
        fare_inr=trip.fare_inr,
        seats_left=trip.total_seats - seats_used,
    )


def filter_trips(
    db: Session,
    origin: str | None = None,
    destination: str | None = None,
    bus_type: str | None = None,
    max_fare: int | None = None,
    page: int = 1,
    limit: int = 10,
) -> tuple[list[TripOut], int]:
    """Reusable trip search and pagination query used by GET /trips and POST /ai/search."""
    query = (
        db.query(Trip, Route)
        .join(Route, Trip.route_id == Route.id)
        .filter(Trip.departure_at >= DESK_NOW)
    )
    if origin:
        query = query.filter(func.lower(Route.origin) == origin.lower())
    if destination:
        query = query.filter(func.lower(Route.destination) == destination.lower())
    if bus_type:
        query = query.filter(func.lower(Trip.bus_type) == bus_type.lower())
    if max_fare is not None:
        query = query.filter(Trip.fare_inr <= max_fare)

    total = query.count()
    rows = query.order_by(Trip.id.asc()).offset((page - 1) * limit).limit(limit).all()

    trip_ids = [trip.id for trip, _ in rows]
    seats_used_by_trip: dict[int, int] = {}
    if trip_ids:
        used_rows = (
            db.query(Booking.trip_id, func.coalesce(func.sum(Booking.seats), 0))
            .filter(Booking.trip_id.in_(trip_ids), Booking.status != "cancelled")
            .group_by(Booking.trip_id)
            .all()
        )
        seats_used_by_trip = {tid: int(used) for tid, used in used_rows}

    items = [
        _trip_to_out(trip, route, seats_used_by_trip.get(trip.id, 0))
        for trip, route in rows
    ]
    return items, total


@app.get("/health", response_model=HealthResponse)
def health():
    """Health check endpoint."""
    return {"status": "ok"}


@app.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Register a new passenger account and return a JWT access token."""
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role="passenger",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.role)
    return {"access_token": token, "token_type": "bearer"}


@app.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """Authenticate an existing user and return a JWT access token."""
    user = db.query(User).filter(User.email == payload.email).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Wrong email or password",
        )

    token = create_access_token(user.id, user.role)
    return {"access_token": token, "token_type": "bearer"}


@app.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    """Return the authenticated user's profile without password_hash."""
    return current_user


@app.get("/trips", response_model=TripPage)
def list_trips(
    origin: str | None = None,
    destination: str | None = None,
    bus_type: str | None = None,
    max_fare: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Search and paginate upcoming trips departing at or after DESK_NOW."""
    items, total = filter_trips(
        db,
        origin=origin,
        destination=destination,
        bus_type=bus_type,
        max_fare=max_fare,
        page=page,
        limit=limit,
    )
    return TripPage(items=items, total=total, page=page, limit=limit)


@app.get("/trips/{trip_id}", response_model=TripOut)
def get_trip(trip_id: int, db: Session = Depends(get_db)):
    """Fetch a single trip (past or future) with live seats_left."""
    row = (
        db.query(Trip, Route)
        .join(Route, Trip.route_id == Route.id)
        .filter(Trip.id == trip_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    trip, route = row
    seats_used = int(
        db.query(func.coalesce(func.sum(Booking.seats), 0))
        .filter(Booking.trip_id == trip.id, Booking.status != "cancelled")
        .scalar()
    )
    return _trip_to_out(trip, route, seats_used)


@app.post("/bookings", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    """Create a held booking atomically and queue a background notification."""
    _begin_write_transaction(db)
    try:
        trip_query = db.query(Trip).filter(Trip.id == payload.trip_id)
        if db.bind is not None and db.bind.dialect.name != "sqlite":
            trip_query = trip_query.with_for_update()
        trip = trip_query.first()
        if trip is None:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")

        if trip.departure_at < DESK_NOW:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Trip has already departed",
            )

        seats_used = int(
            db.query(func.coalesce(func.sum(Booking.seats), 0))
            .filter(Booking.trip_id == trip.id, Booking.status != "cancelled")
            .scalar()
        )
        seats_left = trip.total_seats - seats_used
        if payload.seats > seats_left:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only {seats_left} seats left on this trip",
            )

        booking = Booking(
            trip_id=trip.id,
            passenger_id=current_user.id,
            seats=payload.seats,
            amount_inr=payload.seats * trip.fare_inr,
            status="held",
            created_at=DESK_NOW,
        )
        db.add(booking)
        db.commit()
        db.refresh(booking)
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise

    background_tasks.add_task(
        _write_booking_notification,
        booking.id,
        booking.trip_id,
        booking.seats,
        booking.amount_inr,
    )
    return booking


@app.get("/bookings", response_model=BookingPage)
def list_bookings(
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(require_roles("passenger", "operator")),
    db: Session = Depends(get_db),
):
    """List bookings: passengers see only their own; operators see all."""
    query = db.query(Booking)
    if current_user.role == "passenger":
        query = query.filter(Booking.passenger_id == current_user.id)
    if status_filter:
        query = query.filter(Booking.status == status_filter)

    total = query.count()
    items = query.order_by(Booking.id.asc()).offset((page - 1) * limit).limit(limit).all()
    return BookingPage(items=items, total=total, page=page, limit=limit)


@app.post("/bookings/{booking_id}/pay", response_model=BookingOut)
def pay_booking(
    booking_id: int,
    current_user: User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    """Confirm a held booking atomically and record a charge entry in the ledger."""
    _begin_write_transaction(db)
    try:
        booking_query = db.query(Booking).filter(Booking.id == booking_id)
        if db.bind is not None and db.bind.dialect.name != "sqlite":
            booking_query = booking_query.with_for_update()
        booking = booking_query.first()
        if booking is None:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        if booking.passenger_id != current_user.id:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your booking")

        if booking.status != "held":
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only held bookings can be paid",
            )

        booking.status = "confirmed"
        db.add(
            Ledger(
                booking_id=booking.id,
                entry_type="charge",
                amount_inr=booking.amount_inr,
            )
        )
        db.commit()
        db.refresh(booking)
        return booking
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise


@app.patch("/bookings/{booking_id}/status", response_model=BookingOut)
def update_booking_status(
    booking_id: int,
    payload: BookingStatusUpdate,
    current_user: User = Depends(require_roles("operator", "conductor")),
    db: Session = Depends(get_db),
):
    """Advance booking lifecycle: confirmed -> boarded -> completed."""
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

    allowed_moves = {
        "confirmed": "boarded",
        "boarded": "completed",
    }
    if allowed_moves.get(booking.status) != payload.status:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot transition booking from {booking.status} to {payload.status}",
        )

    booking.status = payload.status
    db.commit()
    db.refresh(booking)
    return booking


@app.post("/bookings/{booking_id}/cancel", response_model=CancelResponse)
def cancel_booking(
    booking_id: int,
    current_user: User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    """Cancel a held or confirmed booking owned by the passenger and calculate refund."""
    _begin_write_transaction(db)
    try:
        booking_query = db.query(Booking).filter(Booking.id == booking_id)
        if db.bind is not None and db.bind.dialect.name != "sqlite":
            booking_query = booking_query.with_for_update()
        booking = booking_query.first()
        if booking is None:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        if booking.passenger_id != current_user.id:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your booking")

        if booking.status not in ("held", "confirmed"):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Booking cannot be cancelled",
            )

        refund_inr = 0
        if booking.status == "confirmed":
            trip = db.query(Trip).filter(Trip.id == booking.trip_id).one()
            hours = hours_until(trip.departure_at, DESK_NOW)
            if hours >= 24:
                pct = 90
            elif hours >= 12:
                pct = 50
            else:
                pct = 0
            refund_inr = booking.amount_inr * pct // 100
            if refund_inr > 0:
                db.add(
                    Ledger(
                        booking_id=booking.id,
                        entry_type="refund",
                        amount_inr=refund_inr,
                    )
                )

        booking.status = "cancelled"
        db.commit()
        return CancelResponse(id=booking.id, status="cancelled", refund_inr=refund_inr)
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise


@app.get("/operator/summary", response_model=OperatorSummary)
def operator_summary(
    current_user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """Return revenue, booking counts by status, and busiest route."""
    ledger_totals = dict(
        db.query(Ledger.entry_type, func.coalesce(func.sum(Ledger.amount_inr), 0))
        .group_by(Ledger.entry_type)
        .all()
    )
    charges = int(ledger_totals.get("charge", 0))
    refunds = int(ledger_totals.get("refund", 0))
    revenue_inr = charges - refunds

    status_rows = (
        db.query(Booking.status, func.count(Booking.id))
        .group_by(Booking.status)
        .all()
    )
    bookings_by_status = {st: int(cnt) for st, cnt in status_rows if cnt > 0}

    busiest = (
        db.query(
            Route.id,
            Route.origin,
            Route.destination,
            func.coalesce(func.sum(Booking.seats), 0).label("total_seats"),
        )
        .join(Trip, Trip.route_id == Route.id)
        .join(Booking, Booking.trip_id == Trip.id)
        .filter(Booking.status != "cancelled")
        .group_by(Route.id, Route.origin, Route.destination)
        .order_by(func.sum(Booking.seats).desc(), Route.id.asc())
        .first()
    )
    if busiest is None:
        busiest_route = None
        busiest_route_seats = 0
    else:
        busiest_route = f"{busiest.origin} to {busiest.destination}"
        busiest_route_seats = int(busiest.total_seats)

    return OperatorSummary(
        revenue_inr=revenue_inr,
        bookings_by_status=bookings_by_status,
        busiest_route=busiest_route,
        busiest_route_seats=busiest_route_seats,
    )


@app.post("/operator/release-stale-holds", response_model=ReleaseStaleHoldsResponse)
def release_stale_holds(
    current_user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """Cancel held bookings created strictly more than 15 minutes before DESK_NOW."""
    cutoff = (datetime.strptime(DESK_NOW, FMT) - timedelta(minutes=15)).strftime(FMT)
    _begin_write_transaction(db)
    try:
        stale = (
            db.query(Booking)
            .filter(Booking.status == "held", Booking.created_at < cutoff)
            .order_by(Booking.id.asc())
            .all()
        )
        ids = [b.id for b in stale]
        for booking in stale:
            booking.status = "cancelled"
        db.commit()
        return ReleaseStaleHoldsResponse(released=len(ids), booking_ids=ids)
    except Exception:
        db.rollback()
        raise


@app.get("/routes/{route_id}/timetable", response_model=list[TimetableItem])
def route_timetable(
    route_id: int,
    operator_a: str = Query(...),
    operator_b: str = Query(...),
    db: Session = Depends(get_db),
):
    """Merge upcoming trips for two operators on a route using merge_sorted."""
    route = db.query(Route).filter(Route.id == route_id).first()
    if route is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")

    def _operator_trips(op_name: str) -> list[dict]:
        rows = (
            db.query(Trip)
            .filter(
                Trip.route_id == route_id,
                Trip.departure_at >= DESK_NOW,
                Trip.operator == op_name,
            )
            .order_by(Trip.departure_at.asc(), Trip.id.asc())
            .all()
        )
        return [
            {
                "trip_id": t.id,
                "operator": t.operator,
                "departure_at": t.departure_at,
            }
            for t in rows
        ]

    list_a = _operator_trips(operator_a)
    list_b = _operator_trips(operator_b)
    return merge_sorted(list_a, list_b, key=lambda item: item["departure_at"])


@app.post("/ai/search", response_model=AISearchResponse)
def ai_search(payload: AISearchRequest, db: Session = Depends(get_db)):
    """Parse a natural-language trip query, validate it, and return top 5 matches."""
    try:
        parsed = extract_trip_query(payload.query)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to understand trip query: {exc}",
        ) from exc

    trips, total = filter_trips(
        db,
        origin=parsed.origin,
        destination=parsed.destination,
        bus_type=parsed.bus_type,
        max_fare=parsed.max_fare_inr,
        page=1,
        limit=5,
    )
    return AISearchResponse(parsed=parsed, total=total, trips=trips)


@app.get("/advisories/search", response_model=list[AdvisoryResult])
def advisories_search(
    q: str = Query(..., min_length=3),
    top_k: int = Query(default=3, ge=1, le=8),
):
    """Rank passenger advisories by cosine similarity against hashed embeddings."""
    return search_advisories(q, top_k=top_k)
