# Gym Tracker API foundation

## Requirements

Python 3.11 or newer and a PostgreSQL database. Supabase direct PostgreSQL connection strings work with the same SQLAlchemy configuration. Use the database URL for the intended direct or pooled connection and include `sslmode=require` when required by the provider.

## Local setup

From this directory, create a virtual environment and install the locked dependencies with `uv`:

```powershell
uv sync
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

Set `DATABASE_URL`, `SUPABASE_URL`, and `REDIS_URL` in the environment. `SUPABASE_URL` is a temporary source for the Supabase issuer and JWKS URL; revisit it in a later stage. Set `CORS_ALLOWED_ORIGINS` to a comma-separated list of exact application origins (for example, `http://localhost:3000,https://gym.example.com`). It defaults to the local React origin. `APP_NAME` is optional. Keep credentials out of source control.

## Run

```powershell
uv run uvicorn app.main:app --reload
```

API requests use Supabase JWTs verified against the project's JWKS with the `authenticated` audience. Redis enforces a token bucket per user (or per client IP for requests without a bearer token), with a capacity of 30 and refill of 10 tokens per minute. Requests fail closed if Redis is unavailable. CORS only allows configured application origins, and interactive API documentation is disabled.

## Migrations

Apply the migration history:

```powershell
uv run alembic upgrade head
```

Create a migration after adding models in a later feature:

```powershell
uv run alembic revision --autogenerate -m "describe schema change"
```

The initial migration deliberately creates no business tables. Model metadata is an empty SQLAlchemy declarative base. For authenticated database access, use `get_user_session(user_id)` to establish transaction-local `app.user_id` context; it is cleared automatically when the transaction ends and setup errors abort the request.

## Manual verification

These checks use a placeholder URL and do not connect to PostgreSQL:

```bash
export DATABASE_URL='postgresql+psycopg://user:password@localhost:5432/testdb'
export SUPABASE_URL='https://your-project.supabase.co'
uv sync
uv run python -c "from app.main import app; from app.db import Base; print(app.title, list(Base.metadata.tables))"
uv run alembic upgrade head --sql
```

The import check should print:

```text
Gym Tracker API []
```

The offline migration check should print SQL containing `CREATE TABLE alembic_version` and an insert for revision `0001_initial`. It should not create any application tables or require a running database.

To manually start the app, set `DATABASE_URL` to a real local or test PostgreSQL URL in `.env`, then run:

```bash
uv run uvicorn app.main:app --reload
```

Expected startup output includes `Uvicorn running on http://127.0.0.1:8000`. Interactive API documentation and the OpenAPI schema are disabled, so `/docs`, `/redoc`, and `/openapi.json` are unavailable.

## Security integration tests

The regular backend tests use mocks for service calls. To include the pooled PostgreSQL and Redis boundary tests, set `TEST_DATABASE_URL` to an isolated PostgreSQL test database and `REDIS_TEST_URL` to a disposable Redis instance, then run:

```bash
export TEST_DATABASE_URL='postgresql+psycopg://test:password@localhost:5432/gym_tracker_test'
export REDIS_TEST_URL='redis://localhost:6379/1'
uv run pytest
```

The PostgreSQL test checks transaction-local identity reset after commit and rollback using a single pooled connection. The Redis test checks the 30-request burst and refill behavior. These test URLs must point only to disposable test services.

For a bounded HTTP check with Burp, start a disposable local Redis instance and configure `DATABASE_URL` to an unused local test URL, `SUPABASE_URL` to a placeholder project URL, and `REDIS_URL` to that Redis instance. Then run `uv run python rate_limit_smoke.py`. This starts a separate probe app on `127.0.0.1:8001` with only the test route `GET /__test/rate-limit`; it does not add a route to the product app. Use a fresh disposable Redis instance or delete `rate:ip:127.0.0.1` from that test Redis before each run. In Burp Intruder, target only `127.0.0.1:8001`, send 31 sequential requests in under six seconds with concurrency set to 1 and no added delay, and confirm the first 30 return HTTP 200 and the next is HTTP 429. Stop after this bounded burst. Redis refills one token every six seconds. Do not run a high-volume flood.
