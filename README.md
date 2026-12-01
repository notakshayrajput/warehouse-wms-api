# Warehouse WMS API

Django REST Framework API for the 5x5 warehouse management exercise: token auth,
role-based access (ADMIN / AUDITOR / TECHNICIAN), pallet load/unload with an audit
trail, shuttle status, and an auditor dashboard with 7-day occupancy history.

The overall project overview, design notes (`DESIGN.md`) and AI usage notes
(`AI_USAGE.md`) live in the UI repository (`warehouse-wms-ui`), which links here.

## Runtime

- **Python 3.12** (tested); 3.11+ should work.
- Django 5.2, Django REST Framework 3.18. Exact versions are pinned in `requirements.txt`.
- SQLite locally; PostgreSQL (or any `DATABASE_URL` supported by dj-database-url) when hosted.

## Setup

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # then edit the EVAL_* values
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

**macOS / Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # then edit the EVAL_* values
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

Check it is up: `curl http://127.0.0.1:8000/health/` returns `{"status": "ok"}`.

A `.env` file in the repository root is loaded automatically for local convenience;
real environment variables always take precedence. Never commit `.env`.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `SQLITE_PATH` | `./db.sqlite3` | SQLite file used when `DATABASE_URL` is not set |
| `DATABASE_URL` | unset | Hosted database URL (e.g. PostgreSQL); overrides `SQLITE_PATH` |
| `DJANGO_SECRET_KEY` | insecure dev key (with a warning) | Required when `DJANGO_DEBUG=false` |
| `DJANGO_DEBUG` | `true` | Set `false` when hosted |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated host names |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated UI origins (a trailing `/` is stripped) |
| `CSRF_TRUSTED_ORIGINS` | empty | Optional; only needed for the Django admin over HTTPS |
| `EVAL_ADMIN_USERNAME` / `EVAL_ADMIN_PASSWORD` | unset | Demo admin created by `seed_demo` |
| `EVAL_AUDITOR_USERNAME` / `EVAL_AUDITOR_PASSWORD` | unset | Demo auditor |
| `EVAL_TECHNICIAN_USERNAME` / `EVAL_TECHNICIAN_PASSWORD` | unset | Demo technician |

There are no default passwords. If a username/password pair is missing, `seed_demo`
prints a warning and skips that account.

## Demo data: `python manage.py seed_demo`

Idempotent and non-destructive; safe to run on every deploy:

1. Ensures the 25 grid locations (A1 = transfer point) and shuttle `SHUTTLE-01`
   (IDLE, 87%). The grid is also created by migration `warehouse/0002`.
2. Creates or updates the three `EVAL_*` demo users (sets role, re-activates,
   resets the password).
3. **Only if the pallet table is empty**, generates sample history: a deterministic
   (`random.Random(2026)`) simulation of loads and unloads from 7 days ago 00:00 UTC
   until one hour ago, run through the same `load_pallet`/`unload_pallet` services as
   the API with backdated timestamps. It ends with 10-14 pallets in stock, which is
   the live state the map shows.

Running it twice creates no duplicate users, locations, shuttles or pallets. There is
no destructive reset command; to start over, point `SQLITE_PATH` at a new file.

## Tests

```bash
python manage.py test
```

58 Django tests (`accounts/tests/`, `warehouse/tests/`, `config/tests.py`):
login (valid, wrong password, inactive), role 403s, load/unload success and
Movement rows, A1 and unknown-location 400s, occupied/empty/duplicate 409s,
identifier reuse after unload, field validation, dashboard summary and history
(today equals the live map), user admin rules (self-deactivation, last admin,
token revocation, staff flags follow role, read-only `/admin/`), concurrent loads on
SQLite (two threads, same cell -> one 201 + one 409), `seed_demo` idempotency and CORS
origin parsing. Tests use a throwaway file database (`test_db.sqlite3`, removed
afterwards) so the concurrency test can use real threads.

## API

All endpoints are JSON with trailing slashes. Authenticate with
`Authorization: Token <key>` from the login response.

| Method | Path | Roles | Notes |
|---|---|---|---|
| GET | `/health/` | public | DB ping, `{"status": "ok"}` |
| POST | `/api/auth/login/` | public | `{username, password}` -> `{token, user}`; 400 on bad credentials or inactive user |
| POST | `/api/auth/logout/` | any | Deletes the token; 204 |
| GET | `/api/auth/me/` | any | Current user |
| GET | `/api/locations/` | any | 25 cells, row then column, with current pallet |
| GET | `/api/pallets/` | any | `?status=IN_STOCK` (default) / `UNLOADED` / `ALL`, `?search=`; newest first, max 200 |
| GET | `/api/pallets/{id}/` | any | One pallet |
| POST | `/api/operations/load/` | TECHNICIAN, ADMIN | `{pallet_number, barcode, product_name, quantity, location}` -> 201 |
| POST | `/api/operations/unload/` | TECHNICIAN, ADMIN | `{location}` -> 200, pallet now `UNLOADED` |
| GET | `/api/movements/` | any | `?limit=` (default 50, max 200), newest first |
| GET | `/api/shuttle/` | any | The shuttle |
| GET | `/api/dashboard/summary/` | AUDITOR, ADMIN | Occupancy, quantities, today's loads/unloads, oldest pallet |
| GET | `/api/dashboard/history/` | AUDITOR, ADMIN | `?days=7` (1-31), daily rows oldest -> today |
| GET / POST | `/api/users/` | ADMIN | List (incl. inactive) / create `{username, password, role, first_name?, last_name?}` |
| PATCH | `/api/users/{id}/` | ADMIN | `{role?, is_active?, first_name?, last_name?}` |
| POST | `/api/users/{id}/set-password/` | ADMIN | `{password}` -> 204, revokes the user's tokens |
| DELETE | `/api/users/{id}/` | ADMIN | Soft delete (deactivate + revoke tokens) -> 204 |

Errors follow DRF conventions: `400 {"field": ["message"]}` for validation,
`409 {"detail": "Location B2 is already occupied."}` for conflicts with the current
stock, `401` without a valid token, `403` when the role is not allowed, `404` unknown id.

### Key rules

- `A1` is the transfer point: it never stores a pallet (400 on load/unload).
- Each load creates a new pallet record; pallet number (stored uppercase) and barcode
  must be unique only among in-stock pallets, so they can be reused after unload.
- Load and unload run in one transaction with `SELECT ... FOR UPDATE` on the location
  row (on SQLite, IMMEDIATE transactions serialise writers instead). Partial unique
  constraints in the database are the final guard; a constraint violation from a
  concurrent request is returned as 409.
- Passwords: 12-128 characters, no whitespace, plus Django's password validators.
  Usernames are unique case-insensitively.
- Admins cannot deactivate or demote themselves, and the last active admin is protected.
- Django's `is_staff`/`is_superuser` are derived from `role` (`User.sync_staff_flags`),
  so only ADMIN-role users can sign in to `/admin/`, and a demoted admin loses it.
  `/admin/` is read-only for users, locations, pallets and movements: every write
  goes through the API services (A1 rule, admin safeguards, Movement audit trail).
  Only the shuttle's display status can be edited there.

### Dashboard history definition

For each UTC day in the window, `occupied` is the number of pallets in stock at the end
of the day (23:59:59.999 UTC), or right now for today, computed from each pallet's
`loaded_at` / `unloaded_at`. `free = 24 - occupied`. `loads` / `unloads` count the
movements recorded that day. Today's value therefore always matches the live map.

## Local (SQLite) vs hosted differences

| | Local evaluation | Hosted |
|---|---|---|
| Database | SQLite at `SQLITE_PATH` | `DATABASE_URL` (PostgreSQL) |
| Concurrency | `select_for_update()` is a no-op on SQLite, so transactions use `transaction_mode: IMMEDIATE` (20 s busy timeout): each write transaction takes the database write lock at `BEGIN` and concurrent writers wait their turn, then get a normal 409 if the cell was taken | Real row locks on the location (`select_for_update()`) |
| Server | `runserver 127.0.0.1:<port> --noreload` | `gunicorn config.wsgi` |
| Debug / static | `DJANGO_DEBUG=true`, runserver serves admin static | `DJANGO_DEBUG=false`, run `python manage.py collectstatic --noinput`; WhiteNoise serves it |
| Secrets | Optional dev fallback key | `DJANGO_SECRET_KEY` required |

Hosted start sequence:

```bash
pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py seed_demo
gunicorn config.wsgi --bind 0.0.0.0:$PORT
```

Free hosting tiers may sleep when idle; the first request after a cold start is slow.

## Project layout

```
config/        settings, urls, wsgi/asgi, /health/ view
accounts/      custom User (role), role permissions, auth + user admin views,
               services.py (admin safety rules), demo_users.py (EVAL_* accounts)
warehouse/     Location, Pallet, Movement, Shuttle models
               services.py   load_pallet / unload_pallet (transactional logic)
               dashboard.py  summary + daily history
               seeding.py    grid, shuttle and sample history for seed_demo
               management/commands/seed_demo.py
```

## Known limitations

- No login rate limiting / lockout.
- Tokens do not expire; they are revoked on logout, deactivation and password reset.
- Shuttle status is read-only data (no simulation), as the brief allows.
- History is computed with a few queries per day; fine for a 24-slot warehouse and
  31-day windows, not tuned for large data sets.
