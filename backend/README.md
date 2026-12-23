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

Set `DATABASE_URL` in `.env` to your PostgreSQL URL. Keep real credentials out of source control. `APP_NAME` is optional.

## Run

```powershell
uv run uvicorn app.main:app --reload
```

The app currently provides only FastAPI's built-in documentation routes; Feature 1 adds no application endpoints.

## Migrations

Apply the migration history:

```powershell
uv run alembic upgrade head
```

Create a migration after adding models in a later feature:

```powershell
uv run alembic revision --autogenerate -m "describe schema change"
```

The initial migration deliberately creates no business tables. Model metadata is an empty SQLAlchemy declarative base until the auth provider and identity model are decided.

## Manual verification

These checks use a placeholder URL and do not connect to PostgreSQL:

```bash
export DATABASE_URL='postgresql+psycopg://user:password@localhost:5432/testdb'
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

Expected startup output includes `Uvicorn running on http://127.0.0.1:8000`. The FastAPI documentation should load at `http://127.0.0.1:8000/docs`.
