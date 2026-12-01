# Warehouse WMS API

Django REST Framework API for the 5x5 warehouse management exercise: token auth,
role-based access (ADMIN / AUDITOR / TECHNICIAN), pallet load/unload with an audit
trail, shuttle status, and an auditor dashboard with 7-day occupancy history.

The overall project overview, design notes (`DESIGN.md`) and AI usage notes
(`AI_USAGE.md`) live in the UI repository (`warehouse-wms-ui`), which links here.

## Runtime

- **Python 3.12** (tested); 3.11+ should work.
- Django 5.2, Django REST Framework 3.18. Exact versions are pinned in `requirements.txt`.
- SQLite, locally and on PythonAnywhere (see [Deployment](#deployment-pythonanywhere)).
  Any `DATABASE_URL` supported by dj-database-url (e.g. PostgreSQL) also works.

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
| `DATABASE_URL` | unset | Optional database URL (e.g. PostgreSQL); overrides `SQLITE_PATH` |
| `DJANGO_SECRET_KEY` | insecure dev key (with a warning) | Required when `DJANGO_DEBUG=false` |
| `DJANGO_DEBUG` | `true` | Set `false` when hosted |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated host names |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated UI origins (a trailing `/` is stripped) |
| `CSRF_TRUSTED_ORIGINS` | empty | Optional; only needed for the Django admin over HTTPS |
| `DJANGO_SECURE_SSL_REDIRECT` | `true` | Read only when `DJANGO_DEBUG=false`; HTTP -> HTTPS redirect |
| `DJANGO_SECURE_HSTS_SECONDS` | `3600` | Read only when `DJANGO_DEBUG=false`; HSTS `max-age` |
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

## Tests and linting

```bash
python manage.py test
pip install -r requirements-dev.txt   # ruff, dev only
ruff check . && ruff format --check .
```

Ruff is configured in `pyproject.toml` (line length 100; rules E, F, I, B, UP, DJ;
migrations excluded).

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

## Deployment (PythonAnywhere)

Hosted at <https://notakshayrajput.pythonanywhere.com> (free tier, Python 3.12, manual
WSGI configuration, SQLite on the persistent disk). Paths below use the account name
`notakshayrajput`.

### 1. Code and virtualenv (Bash console)

```bash
cd ~
git clone https://github.com/notakshayrajput/warehouse-wms-api.git warehouse-wms-api
cd ~/warehouse-wms-api
mkvirtualenv --python=/usr/bin/python3.12 wms-api   # creates and activates ~/.virtualenvs/wms-api
# (equivalent without virtualenvwrapper: python3.12 -m venv ~/.virtualenvs/wms-api
#  && source ~/.virtualenvs/wms-api/bin/activate)
pip install -r requirements.txt
```

### 2. Production settings in `.env`

```bash
mkdir -p ~/data                      # persistent home for the SQLite file, outside the repo
cp .env.example .env
chmod 600 .env
python -c "import secrets; print(secrets.token_urlsafe(50))"   # copy the output
nano .env
```

Set these values and **delete the `EVAL_*` lines** (demo passwords are never stored on
the server; they are exported for one command in step 3):

```dotenv
DJANGO_SECRET_KEY=<the generated value>
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=notakshayrajput.pythonanywhere.com
CORS_ALLOWED_ORIGINS=https://warehouse-wms-ui.vercel.app
CSRF_TRUSTED_ORIGINS=https://notakshayrajput.pythonanywhere.com
DJANGO_SECURE_SSL_REDIRECT=
DJANGO_SECURE_HSTS_SECONDS=
SQLITE_PATH=/home/notakshayrajput/data/wms.sqlite3
DATABASE_URL=
```

### 3. Database, static files and demo data (same console, virtualenv active)

```bash
python manage.py check --deploy          # expect: no issues (2 silenced)
python manage.py migrate --noinput
python manage.py collectstatic --noinput # -> ~/warehouse-wms-api/staticfiles

# Demo users: exported in this console only (read -s keeps passwords out of history).
export EVAL_ADMIN_USERNAME=demo_admin EVAL_AUDITOR_USERNAME=demo_auditor EVAL_TECHNICIAN_USERNAME=demo_technician
read -rsp "Admin password: " EVAL_ADMIN_PASSWORD; echo
read -rsp "Auditor password: " EVAL_AUDITOR_PASSWORD; echo
read -rsp "Technician password: " EVAL_TECHNICIAN_PASSWORD; echo
export EVAL_ADMIN_PASSWORD EVAL_AUDITOR_PASSWORD EVAL_TECHNICIAN_PASSWORD
python manage.py seed_demo
unset EVAL_ADMIN_PASSWORD EVAL_AUDITOR_PASSWORD EVAL_TECHNICIAN_PASSWORD
```

### 4. Web tab

| Setting | Value |
|---|---|
| Source code | `/home/notakshayrajput/warehouse-wms-api` |
| Working directory | `/home/notakshayrajput/warehouse-wms-api` |
| Virtualenv | `/home/notakshayrajput/.virtualenvs/wms-api` |
| WSGI configuration file | Open `/var/www/notakshayrajput_pythonanywhere_com_wsgi.py`, replace its whole content with [`deploy/pythonanywhere_wsgi.py`](deploy/pythonanywhere_wsgi.py), save |
| Static files | URL `/static/` -> Directory `/home/notakshayrajput/warehouse-wms-api/staticfiles` |
| Security | **Force HTTPS**: enabled |

Click **Reload**, then check that `https://notakshayrajput.pythonanywhere.com/health/`
returns `{"status": "ok"}`. Point the UI's `VITE_API_BASE_URL` at
`https://notakshayrajput.pythonanywhere.com` and make sure the UI's exact origin is in
`CORS_ALLOWED_ORIGINS`.

**Updating:**

```bash
cd ~/warehouse-wms-api && workon wms-api
git pull
pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py collectstatic --noinput
```

then **Reload** on the Web tab. Server errors (with tracebacks) appear in the error log
linked from the Web tab.

### Production settings and `check --deploy`

With `DJANGO_DEBUG=false` the settings require `DJANGO_SECRET_KEY` (startup fails
without it) and enable `SECURE_PROXY_SSL_HEADER` (TLS ends at PythonAnywhere's proxy),
`SECURE_SSL_REDIRECT`, secure session and CSRF cookies, HSTS (`max-age` 3600 by default;
raise `DJANGO_SECURE_HSTS_SECONDS` once HTTPS is confirmed), WhiteNoise as a fallback
static server, and logging of server errors to stderr. `manage.py check --deploy` then
reports no issues. Two recommendations are intentionally silenced in
`config/settings.py`: `security.W005` (HSTS `includeSubDomains`) and `security.W021`
(HSTS preload). The app lives on the shared `pythonanywhere.com` parent domain, which we
do not control and must not pin to HTTPS for other tenants' subdomains.

## Local vs hosted differences

| | Local / evaluator run | PythonAnywhere |
|---|---|---|
| Database | SQLite at `SQLITE_PATH` (the evaluator supplies a temporary file; default `./db.sqlite3`) | SQLite at `/home/notakshayrajput/data/wms.sqlite3` on the persistent disk: survives reloads and redeploys, and lives outside the repo so `git` never touches it |
| Concurrency | `select_for_update()` is a no-op on SQLite, so transactions use `transaction_mode: IMMEDIATE` (20 s busy timeout): each write transaction takes the write lock at `BEGIN`, concurrent writers wait their turn, then get a normal 409 if the cell was taken | Same SQLite locking. The free tier also has a single web worker, so requests are handled one at a time |
| Server | `runserver 127.0.0.1:<port> --noreload` | PythonAnywhere's uWSGI, via the WSGI file above |
| Debug / static | `DJANGO_DEBUG=true`; runserver serves admin static | `DJANGO_DEBUG=false`; `collectstatic` into `staticfiles/`, served by the `/static/` mapping |
| HTTPS | Plain HTTP on localhost | Force HTTPS, `SECURE_SSL_REDIRECT`, HSTS, secure cookies |
| Secrets | Optional dev fallback key; `EVAL_*` may sit in a local `.env` | `.env` (chmod 600) holds `DJANGO_SECRET_KEY`; `EVAL_*` are only exported for the `seed_demo` run |
| Availability | While the evaluator runs it | Always on, no cold starts. Free-tier web apps expire unless extended: use the extend button on the Web tab before the date shown there (monthly) |

Other hosts: `config/wsgi.py` works with `gunicorn config.wsgi`, and `DATABASE_URL`
(e.g. PostgreSQL, where `select_for_update()` takes real row locks) overrides
`SQLITE_PATH`.

## Project layout

```
config/        settings, urls, wsgi/asgi, /health/ view
deploy/        pythonanywhere_wsgi.py (WSGI file template for PythonAnywhere)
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
