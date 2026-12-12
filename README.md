# SeatDesk — Secured Seat-Booking Desk for Intercity Bus Travel

SeatDesk is an integrated intercity bus seat-inventory, booking, operations, and offline travel-assistant system built with FastAPI, SQLAlchemy 2.x, SQLite, plain HTML/CSS/JavaScript, and deterministic synthetic data.

---

## 1. Run

### Windows (PowerShell)

```powershell
git clone <your-repo-url>
cd SeatDesk
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python load_seed.py
```

### Linux / macOS (bash/zsh)

```bash
git clone <your-repo-url>
cd SeatDesk
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python load_seed.py
```

### Start Services and Run Verification

Run the backend API and the frontend static server in **two separate terminals** (with the virtual environment activated in each):

- **Terminal 1 — Backend API (`http://127.0.0.1:8000`):**
  ```bash
  python -m uvicorn main:app --port 8000
  ```
- **Terminal 2 — Frontend Browser Client (`http://localhost:5500`):**
  ```bash
  python -m http.server 5500 --directory web
  ```
  Open `http://localhost:5500` in your browser (use `localhost`, not `127.0.0.1`, to match the API CORS policy).
- **Terminal 3 (or after stopping servers) — Automated Verification:**
  ```bash
  python scripts/run_reports.py
  python scripts/verify_walkthrough.py
  python -m unittest discover -s tests -v
  ```

---

## 2. Configuration

Environment variables are loaded from `.env` via `python-dotenv` (`.env.example` provides runnable defaults for local evaluation):

| Variable | Default in `.env.example` | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./seatdesk.db` | SQLAlchemy database connection string (defaults to local SQLite). |
| `JWT_SECRET` | `seatdesk-development-only-secret-change-before-production` | HS256 HMAC signing secret (>= 32 characters to avoid `InsecureKeyLengthWarning`). Replace in production. |
| `JWT_EXPIRE_MINUTES` | `60` | Access token lifetime in minutes. |
| `LLM_MODE` | `mock` | Assistant mode (`mock` uses offline deterministic `mock_llm.py`). |
| `GEMINI_API_KEY` | *(blank)* | Optional placeholder for hosted Gemini mode; not required in `mock` mode. |

### Key Implementation Notes

- **Fixed Desk Clock vs. JWT Expiry Clock:** All booking, trip filtering, stale-hold cutoff (`15` minutes before `DESK_NOW`), and cancellation refund rules use the fixed deterministic clock `DESK_NOW = "2026-12-01 09:00:00"` stored as `YYYY-MM-DD HH:MM:SS` text. JWT `exp` claims use real UTC wall-clock time (`datetime.now(timezone.utc)`) so tokens expire normally.
- **SQLite Default & Optional PostgreSQL:** SQLite is configured with `check_same_thread=False`, `PRAGMA foreign_keys=ON`, and `BEGIN IMMEDIATE` write locks on booking/payment/cancellation transactions to prevent concurrent overselling or duplicate charges. `load_seed.py` also includes `_reset_postgres_sequences()` to advance serial sequences via `setval(pg_get_serial_sequence(...))` if a PostgreSQL `DATABASE_URL` is configured (PostgreSQL driver `psycopg` is optional and not installed by default).
- **Offline Mock Mode vs. Optional Hosted Gemini:** `llm_client.py` implements `LLM_MODE=mock` using `mock_parse_trip_request` and `mock_embed` with zero network calls or API keys. Hosted Gemini (`google-genai`) is optional and not implemented.
- **Synthetic Data Notice:** All routes, bus operators (`Coastline Express`, `Highway Kings`), fares, users, and passenger advisories are 100% synthetic and fictional—not real redBus data, pricing, or policy.
- **Demo Accounts (password `SeatDesk@2026`):**
  - Operators: `ops.manager@seatdesk.test`, `ops.lead@seatdesk.test`
  - Conductors: `conductor.one@seatdesk.test`, `conductor.two@seatdesk.test`
  - Passengers: `aarav@mail.test`, `diya@mail.test`, `kabir@mail.test`, `rohan@mail.test`, `dev@mail.test`, `ishaan@mail.test` (and 10 additional seeded passengers)

---

## 3. Endpoint Table

| Method | Path | Authorized Role | Purpose | Success | Failures |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/health` | Anyone | Service health check | `200` | — |
| `POST` | `/auth/register` | Anyone | Register new `passenger` account | `201` | `400`, `422` |
| `POST` | `/auth/login` | Anyone | Authenticate user and issue HS256 JWT | `200` | `401`, `422` |
| `GET` | `/auth/me` | Any signed-in user | Return authenticated user profile (no `password_hash`) | `200` | `401` |
| `GET` | `/trips` | Anyone | Search and paginate trips departing `>= DESK_NOW` | `200` | `422` |
| `GET` | `/trips/{trip_id}` | Anyone | Fetch single trip (past or future) with `seats_left` | `200` | `404` |
| `POST` | `/bookings` | `passenger` | Atomically hold 1–6 seats and queue `notifications.log` write | `201` | `400`, `401`, `403`, `404`, `422` |
| `GET` | `/bookings` | `passenger` (own), `operator` (all) | Paginated booking list with optional `status` filter | `200` | `401`, `403`, `422` |
| `POST` | `/bookings/{booking_id}/pay` | `passenger` (owner) | Confirm `held` booking and append `charge` ledger row | `200` | `400`, `401`, `403`, `404` |
| `PATCH` | `/bookings/{booking_id}/status` | `operator`, `conductor` | Advance lifecycle (`confirmed->boarded`, `boarded->completed`) | `200` | `400`, `401`, `403`, `404`, `422` |
| `POST` | `/bookings/{booking_id}/cancel` | `passenger` (owner) | Cancel `held`/`confirmed` booking and compute refund | `200` | `400`, `401`, `403`, `404` |
| `GET` | `/operator/summary` | `operator` | Net revenue, booking counts by status, busiest route | `200` | `401`, `403` |
| `POST` | `/operator/release-stale-holds` | `operator` | Cancel `held` bookings older than 15 minutes (`< 2026-12-01 08:45:00`) | `200` | `401`, `403` |
| `GET` | `/routes/{route_id}/timetable` | Anyone | Merge two operators' upcoming trips via `merge_sorted` | `200` | `404`, `422` |
| `POST` | `/ai/search` | Anyone | Parse natural-language trip search (`TripQuery`) and return top 5 matches | `200` | `422`, `502` |
| `GET` | `/advisories/search` | Anyone | Rank passenger advisories by cosine similarity on `mock_embed` vectors | `200` | `422` |

---

## 4. Algorithms

| Function | Approach | Time Complexity | Space Complexity | Measured Counts (50 trips) |
| --- | --- | --- | --- | --- |
| `merge_sorted(a, b, key)` | Two-pointer single pass (`a` wins ties; no `sort`/`sorted`) | `O(n + m)` | `O(n + m)` | — |
| `second_highest_fare(fares)` | Single pass tracking largest and second-largest distinct values | `O(n)` | `O(1)` | `50` elements (`max=1530`, `2nd=1500`) |
| `duplicate_bookings(bookings)` | Single pass counting `(passenger_id, trip_id)` pairs in dict + sort duplicates | `O(n + d log d)` | `O(n)` | `4` duplicate pairs |
| `pairs_for_budget_nested(fares, budget)` | Two nested loops over `i < j` | `O(n^2)` | `O(k)` (`k` = matching pairs) | `1225` comparisons (`50 * 49 / 2`) |
| `pairs_for_budget_hashed(fares, budget)` | Single pass dict mapping fare to earlier indices + output sort | `O(n + k log k)` expected | `O(n + k)` | `50` lookups (`k=4` at 1000, `k=11` at 1500) |

- **Why dictionary lookup is expected `O(1)` on average:** Python dictionaries use open-addressed hash tables that compute a key's hash and probe directly to its slot in constant expected time, independent of the number of fares `n`.
- **Output-sensitive sorting cost:** `pairs_for_budget_hashed` discovers pairs in increasing order of the second index `j`, so sorting the `k` matched pairs by `(i, j)` adds `O(k log k)` time after the `O(n)` scan.

---

## 5. Verification Log

### Part A — Seed Generation, Repeatable Loading, and SQL Reports

**`python seed_data.py`:**
```text
{'users': 20, 'routes': 10, 'trips': 50, 'bookings': 110, 'ledger': 102}
```

**`python load_seed.py` (run twice consecutively):**
```text
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
```

**`python scripts/run_reports.py` (R1–R5):**
```text
=== R1: Route booking performance (excluding cancelled bookings) ===
origin | destination | bookings | seats | amount_inr
Bengaluru | Chennai | 6 | 24 | 16440
Bengaluru | Hyderabad | 11 | 27 | 33070
Chennai | Bengaluru | 9 | 21 | 12230
Goa | Mumbai | 16 | 38 | 37440
Hyderabad | Bengaluru | 7 | 21 | 27900
Hyderabad | Pune | 10 | 18 | 14220
Mumbai | Goa | 7 | 17 | 15450
Mumbai | Pune | 10 | 29 | 9730
Pune | Goa | 8 | 24 | 22100
Pune | Mumbai | 8 | 21 | 6620

=== R2: Bus type revenue over 60000 INR (excluding cancelled bookings) ===
bus_type | amount_inr
AC Seater | 67750
AC Sleeper | 70000

=== R3: Trips without bookings of any status ===
id | origin | destination | bookings
13 | Bengaluru | Hyderabad | 0
17 | Hyderabad | Bengaluru | 0
20 | Hyderabad | Bengaluru | 0
50 | Hyderabad | Pune | 0

=== R4: Stale seat holds created before 2026-12-01 08:45:00 ===
id | created_at
8 | 2026-12-01 08:40:00
11 | 2026-12-01 08:02:00
14 | 2026-12-01 08:34:00
25 | 2026-12-01 08:02:00
28 | 2026-12-01 08:07:00
58 | 2026-12-01 08:41:00
63 | 2026-12-01 08:44:00
78 | 2026-12-01 08:29:00
104 | 2026-12-01 08:36:00
105 | 2026-12-01 08:09:00
106 | 2026-12-01 08:20:00
107 | 2026-12-01 08:21:00

=== R5: Financial ledger summary by entry type ===
entry_type | entries | amount_inr
charge | 90 | 195670
refund | 12 | 12965
```
(Net ledger revenue: `195670 - 12965 = 182705` INR.)

**R3 Interpretation:** An `INNER JOIN` between `trips` and `bookings` would return only **46** of the 50 trips (those with at least one booking). In R3, using `COUNT(*)` instead of `COUNT(b.id)` would report **1** for each of the four empty trips because the `LEFT JOIN` emits one `NULL`-extended booking row per unbooked trip and `COUNT(*)` counts rows rather than non-null booking IDs.

---

### Part B — Walkthrough W01–W28, CORS, Tampered JWT, and Notifications

**`python scripts/verify_walkthrough.py` (JWT values redacted):**
```text
W01 | GET /health -> 200 | {'status': 'ok'}
W02 | POST /auth/login (aarav wrong password) -> 401 | {'detail': 'Wrong email or password'}
W03 | GET /auth/me (aarav) -> 200 | {'id': 5, 'email': 'aarav@mail.test', 'full_name': 'Aarav Rao', 'role': 'passenger'}
W04 | GET /auth/me (no token) -> 401 | {'detail': 'Could not validate credentials'}
W05 | POST /auth/register (new.user@mail.test) -> 201 | {'access_token': '<REDACTED_JWT>', 'token_type': 'bearer'}
W06 | POST /auth/register (duplicate) -> 400 | {'detail': 'Email already registered'}
W07 | POST /auth/register (short password) -> 422 | {'detail': [{'type': 'value_error', 'loc': ['body', 'password'], 'msg': 'Value error, Password must be at least 8 characters long', 'input': 'short', 'ctx': {'error': {}}}]}
W08 | GET /trips -> 200 | total=40 ids=[2, 3, 4, 5, 7, 8, 9, 10, 12, 13] first={'id': 2, 'origin': 'Bengaluru', 'destination': 'Chennai', 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00', 'bus_type': 'AC Sleeper', 'fare_inr': 920, 'seats_left': 26} X-Process-Time=0.035319
W09 | GET /trips?origin=Pune&destination=Goa -> 200 | total=4 ids=[42, 43, 44, 45]
W10 | GET /trips?max_fare=600 -> 200 | total=12 ids=[5, 8, 9, 10, 22, 23, 24, 25, 27, 28]
W11 | GET /trips?origin=pune&destination=goa&max_fare=800 -> 200 | total=2 ids=[42, 43]
W12 | GET /trips?page=2&limit=15 -> 200 | total=40 ids=[20, 22, 23, 24, 25, 27, 28, 29, 30, 32, 33, 34, 35, 37, 38]
W13 | GET /trips?max_fare=0 -> 422; GET /trips?limit=51 -> 422
W14 | GET /trips/22 -> 200 {'id': 22, 'origin': 'Pune', 'destination': 'Mumbai', 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00', 'bus_type': 'AC Seater', 'fare_inr': 280, 'seats_left': 35}; GET /trips/999 -> 404
W15 | GET /operator/summary (aarav) -> 403 | {'detail': 'Insufficient permissions'}
W16 | GET /operator/summary (ops.manager) -> 200 | {'revenue_inr': 182705, 'bookings_by_status': {'cancelled': 18, 'completed': 16, 'confirmed': 62, 'held': 14}, 'busiest_route': 'Goa to Mumbai', 'busiest_route_seats': 38}
W17 | POST /operator/release-stale-holds -> {'released': 12, 'booking_ids': [8, 11, 14, 25, 28, 58, 63, 78, 104, 105, 106, 107]}; repeat -> {'released': 0, 'booking_ids': []}
W18 | GET /operator/summary (ops.manager) -> 200 | {'revenue_inr': 182705, 'bookings_by_status': {'cancelled': 30, 'completed': 16, 'confirmed': 62, 'held': 2}, 'busiest_route': 'Goa to Mumbai', 'busiest_route_seats': 34}
W19 | POST /bookings (trip 22, 3 seats, aarav) -> 201 {'id': 111, 'trip_id': 22, 'passenger_id': 5, 'seats': 3, 'amount_inr': 840, 'status': 'held', 'created_at': '2026-12-01 09:00:00'}; trip 22 seats_left=32; log=booking 111: trip=22 seats=3 amount_inr=840 created_at=2026-12-01 09:00:00
W20 | invalid booking statuses -> [422, 422, 404, 400, 403, 401]
W21 | 4x6 bookings on trip 15 -> ids=[112, 113, 114, 115]; seats_left=0; next -> 400 {'detail': 'Only 0 seats left on this trip'}
W22 | pay 111: diya->403; aarav->200 confirmed; repeat->400
W23 | GET /operator/summary (ops.manager) -> 200 | {'revenue_inr': 183545, 'bookings_by_status': {'cancelled': 30, 'completed': 16, 'confirmed': 63, 'held': 6}, 'busiest_route': 'Bengaluru to Hyderabad', 'busiest_route_seats': 47}
W24 | lifecycle 111: aarav->403; skip->400; held->422; boarded->200; repeat->400; completed->200; cancel->400
W25 | cancels: b3={'id': 3, 'status': 'cancelled', 'refund_inr': 740}, b18={'id': 18, 'status': 'cancelled', 'refund_inr': 2034}, b1={'id': 1, 'status': 'cancelled', 'refund_inr': 0}, b1_repeat=400, b6={'id': 6, 'status': 'cancelled', 'refund_inr': 0}, b2_rohan=403
W26 | GET /bookings?status=held (ops.manager) -> 200 total=5 ids=[38, 112, 113, 114, 115]
W27 | GET /bookings: aarav total=15 ids=[22, 27, 28, 35, 41, 62, 72, 82, 91, 106]; conductor->403; ops total=115
W28 | GET /operator/summary (ops.manager) -> 200 | {'revenue_inr': 180771, 'bookings_by_status': {'cancelled': 34, 'completed': 17, 'confirmed': 59, 'held': 5}, 'busiest_route': 'Bengaluru to Hyderabad', 'busiest_route_seats': 45}
LEDGER | total=105 refunds=14
CORS | localhost:5500 -> 200 allow-origin=http://localhost:5500; evil.test -> 400 allow-origin=None
TAMPERED_JWT | GET /auth/me -> 401 {'detail': 'Could not validate credentials'}
```

---

### Part C — Algorithms, Timetable, AI Search, and Advisory Search

**Algorithms (`algo.py`):**
```text
ALGO_SECOND_HIGHEST: 1500 MAX: 1530
ALGO_DUPLICATE_BOOKINGS: [(6, 15), (15, 48), (18, 47), (20, 43)]
ALGO_BUDGET_1000: nested_comp= 1225 hashed_lookups= 50 pairs= [(0, 25), (2, 24), (23, 42), (27, 42)]
ALGO_BUDGET_1500: nested_comp= 1225 hashed_lookups= 50 pairs= [(0, 34), (2, 33), (17, 29), (20, 30), (20, 43), (25, 40), (35, 45), (35, 47), (42, 44), (45, 46), (46, 47)]
```

**Combined Timetable (`GET /routes/{route_id}/timetable`):**
```text
GET /routes/1/timetable?operator_a=Coastline+Express&operator_b=Highway+Kings -> 200
[{'trip_id': 2, 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00'},
 {'trip_id': 3, 'operator': 'Coastline Express', 'departure_at': '2026-12-02 06:15:00'},
 {'trip_id': 4, 'operator': 'Highway Kings', 'departure_at': '2026-12-02 21:45:00'},
 {'trip_id': 5, 'operator': 'Coastline Express', 'departure_at': '2026-12-03 10:00:00'}]

GET /routes/1/timetable?operator_a=Highway+Kings&operator_b=Nobody -> 200
[{'trip_id': 2, 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00'},
 {'trip_id': 4, 'operator': 'Highway Kings', 'departure_at': '2026-12-02 21:45:00'}]

GET /routes/999/timetable?operator_a=Highway+Kings&operator_b=Nobody -> 404
```

**AI Search (`POST /ai/search`, `LLM_MODE=mock`):**
```text
"Pune to Goa under 800" -> 200 parsed={'origin': 'Pune', 'destination': 'Goa', 'max_fare_inr': 800, 'bus_type': None}, total=2, ids=[42, 43]
"I need an AC sleeper from Mumbai to Goa below INR 1,200" -> 200 parsed={'origin': 'Mumbai', 'destination': 'Goa', 'max_fare_inr': 1200, 'bus_type': 'AC Sleeper'}, total=0, ids=[]
"non ac bus Hyderabad to Pune" -> 200 parsed={'origin': 'Hyderabad', 'destination': 'Pune', 'max_fare_inr': None, 'bus_type': 'Non-AC Seater'}, total=2, ids=[47, 48]
"anything leaving Chennai" -> 200 parsed={'origin': 'Chennai', 'destination': None, 'max_fare_inr': None, 'bus_type': None}, total=4, ids=[7, 8, 9, 10]
"cheap bus to Bengaluru within 600 rupees" -> 200 parsed={'origin': None, 'destination': 'Bengaluru', 'max_fare_inr': 600, 'bus_type': None}, total=3, ids=[8, 9, 10]
"hello there" -> 502 {'detail': 'Unable to understand trip query: Model returned an empty response'}
"Delhi to Jaipur under 500" -> 502 {'detail': 'Unable to understand trip query: Model returned an empty response'}
```

**Cosine Similarity & Advisory Search (`GET /advisories/search`):**
`mock_embed` uses CRC32-hashed bag-of-words counts, so similarity scores reflect shared non-stopword terms rather than semantic synonyms.
```text
COSINE ([1, 0], [1, 0]) -> 1.0
COSINE ([1, 0], [0, 1]) -> 0.0
COSINE ([0, 0], [1, 1]) -> 0.0
COSINE ([1, 2, 3], [2, 4, 6]) -> 1.0
COSINE ([1, 1, 0], [1, 0, 1]) -> 0.4999999999999999

q="refund for cancelling a ticket" -> [{'id': 1, 'title': 'Cancellation and refund policy', 'score': 0.4042}, {'id': 3, 'title': 'Boarding time', 'score': 0.3397}, {'id': 8, 'title': 'Delayed departure', 'score': 0.2981}]
q="luggage kg allowance" -> [{'id': 2, 'title': 'Luggage allowance', 'score': 0.6236}, {'id': 6, 'title': 'Rest stops', 'score': 0.2722}, {'id': 3, 'title': 'Boarding time', 'score': 0.2265}]
q="pay seat hold within minutes" -> [{'id': 5, 'title': 'Seat hold timer', 'score': 0.6025}, {'id': 7, 'title': 'Child fares', 'score': 0.2683}, {'id': 3, 'title': 'Boarding time', 'score': 0.2631}]
q="child ticket" -> [{'id': 7, 'title': 'Child fares', 'score': 0.4243}, {'id': 3, 'title': 'Boarding time', 'score': 0.2774}, {'id': 8, 'title': 'Delayed departure', 'score': 0.1826}]
q="ab" -> 422
```

---

### Part D — Browser Client Verification (F1–F10)

- **Automated static & API contract checks (`tests/test_frontend.py`):** Verified all required DOM IDs, plain CSS flex/grid rules, absence of inline styles/handlers and `innerHTML`, single delegated click listener on `#trip-list`, and backend API responses for F1, F2, F4, F5, F7, F8, F9, and F10.
- **Live browser execution (F1–F10): Pending manual browser verification** (automated Chrome DevTools connection was unavailable in this environment because `DevToolsActivePort` was absent). To run F1–F10 manually:
  1. Run `python load_seed.py` for a fresh database.
  2. Start backend (`python -m uvicorn main:app --port 8000`) and frontend (`python -m http.server 5500 --directory web`).
  3. Open `http://localhost:5500` in a browser with DevTools Network/Console open and execute F1–F10 in order.
