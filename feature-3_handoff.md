# Feature 3 implementation handoff

## Goal

Implement **Feature 3** from the PRD delivery sequence: **exercise catalog, custom exercises, and premade templates**.

- Seeded standard movements: muscle up, pull-up/chin-up, dip, and squat (plus bench and deadlift if included in the 1RM scope — confirm before seeding).
- Private custom exercises owned by a single user, classified as `calisthenics` or `weights` (this classification drives the load model for 1RM estimates in Feature 7).
- Read-only premade workout templates (custom program templates, editing, and copying are **out of scope** for the first release).

## Current baseline

- **Branches:**
  - `Ivan-Wong-SWE/Security` is at `e9de7e18` (`ci(backend): add pytest pythonpath and Postgres/Redis CI services`).
  - `Ivan-Wong-SWE/docs` is at `f3e52945` (`style(backend): fix ruff, black, and mypy issues`), which also holds `prd.md` and `README.md`.
- **Uncommitted items left untouched on purpose:**
  - `.gitignore` (adds `.agents/` — waiting until there is another docs/housekeeping commit).
  - Unrelated frontend edits (`my-app/package.json`, `my-app/src/App.test.tsx`, `my-app/src/pages/login.tsx`, `my-app/src/setupTests.ts`).
  - Untracked scratch/handoff/build artifacts (`.python-version`, `pyproject.toml`, `src/`, `uv.lock`, `backend/cors-trace.zip`, `backend/gym_tracker_backend.egg-info/`, `backend/test.py`, `feature-2-handoff.md`, `feature-2_handoff.md`, `rls-postgres_handoff.md`, `output/`).
- **Existing backend foundation ready to build on:**
  - `backend/app/main.py` — `create_app(app_settings)` with CORS, disabled OpenAPI docs, and global `enforce_rate_limit`.
  - `backend/app/security.py` — `current_user_id`, `owns_user`, `verified_user_id`, and Redis token-bucket rate limiter.
  - `backend/app/db.py` — `Base`, `SessionLocal`, and `get_user_session(user_id)` which sets transaction-local `app.user_id` for RLS and fails closed on setup errors.
  - `backend/alembic/versions/0001_initial_foundation.py` — initial empty foundation revision.
  - `backend/pyproject.toml` — `[tool.pytest.ini_options] pythonpath = ["."]` is configured so plain `uv run --extra test pytest` works locally.
  - `.github/workflows/ci.yaml` — runs `ruff`, `black`, `mypy`, `alembic upgrade head --sql`, and `coverage run -m pytest` with `postgres:16-alpine` and `redis:7-alpine` service containers.
- **Verified baseline test status:** **20 passed, 0 skipped** with PostgreSQL and Redis (18 passed, 2 skipped without `TEST_DATABASE_URL` / `REDIS_TEST_URL`).

## Branching and workflow rules (`AGENTS.md`)

1. **Create a new branch before coding**, following `Owner/feature-name` (for example, `Ivan-Wong-SWE/exercise-catalog`). Branch from whichever base has the latest merged security/CI/style commits (`e9de7e18` + `f3e52945`).
2. **Ask the user to explain before implementing any security-related code** (e.g., table-level RLS policies, ownership checks on new routes).
3. All DB access must use SQLAlchemy ORM or parameterized queries — never string-formatted SQL.
4. Every endpoint touching user data must verify the requester owns that data (and use `get_user_session(user_id)` so PostgreSQL RLS enforces isolation).
5. Write a `pytest` test for every new endpoint, including at least one negative test (wrong user, unauthenticated, malformed UUID, bad input).
6. Keep changes small (one feature per change), do not commit without explicit approval, and wait for owner review before moving on to Feature 4.

## Open decisions to resolve before coding

From `prd.md`:
1. **Premade template contents:** Which templates ship in v1, which exercises are in each, and default order/sets/target reps/rest timer (if any).
2. **Seeded catalog scope:** Confirm whether `bench` and `deadlift` are seeded now (needed for Feature 7 1RM calculations even though pose analysis is excluded) alongside `muscle up`, `pull-up/chin-up`, `dip`, and `squat`.
3. **Custom exercise lifecycle rules:**
   - Can users edit or rename a custom exercise?
   - Can users delete a custom exercise, or should it be soft-deleted/archived once referenced by workouts (Feature 4)?
   - Name uniqueness rules (e.g., case-insensitive per user, conflict with seeded exercise names).
   - Whether custom exercises support per-exercise default rest timer overrides now or in Feature 4.

## Planned scope

### 1. Database models & Alembic migration
- `Exercise` table:
  - `id` (UUID PK), `name`, `slug` or normalized key, `load_model` enum (`calisthenics` | `weights`), `is_system` / `owner_id` (nullable UUID for system-seeded exercises, non-null for private custom exercises), timestamps, optional soft-delete/archive field if agreed.
  - Seed the standard movements via migration or idempotent seed script.
- `WorkoutTemplate` and `WorkoutTemplateExercise` (ordered join) tables:
  - Read-only system templates (`id`, `name`, `description`, ordered exercise entries).
- **RLS policies** (confirm with user before writing):
  - `exercises`: authenticated users can `SELECT` system rows (`owner_id IS NULL`) and `SELECT`/`INSERT`/`UPDATE`/`DELETE` only rows where `owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid`.
  - Templates: readable by authenticated users, not writable via API.

### 2. API endpoints & schemas
Mount routers inside `create_app()` in `backend/app/main.py`:
- `GET /exercises` — list seeded exercises + the authenticated user's private custom exercises (never another user's).
- `POST /exercises` — create a private custom exercise (`name`, `load_model`: `calisthenics` | `weights`). Reject invalid `load_model` or duplicate name.
- `PATCH /exercises/{exercise_id}` / `DELETE /exercises/{exercise_id}` — only if enabled by the agreed custom exercise lifecycle rules; must enforce ownership and return `404` for other users' or malformed IDs.
- `GET /templates` — list read-only premade workout templates with ordered exercises.
- `GET /templates/{template_id}` — fetch a single premade template (`404` if not found).

### 3. Tests (`backend/tests/test_exercises.py`)
- Auth required (`401`) on protected routes.
- Positive tests: list catalog (seeded + own custom), create custom exercise (`calisthenics` and `weights`), list/get premade templates.
- Negative tests:
  - User A cannot read, update, or delete User B's custom exercise (`404`).
  - Invalid `load_model`, empty/too-long name, malformed UUID (`422` / `404`).
  - Attempt to mutate/delete a system-seeded exercise is rejected.
- PostgreSQL RLS integration test (guarded with `@pytest.mark.skipif(not TEST_DATABASE_URL, ...)`): verify with two users that DB-level RLS isolates custom exercises even on a direct query under `get_user_session`.

## Verification commands

Run from `backend/`:

```bash
uv run ruff check app tests
uv run black --check --target-version py312 app tests
uv run mypy app
DATABASE_URL="postgresql+psycopg://user:password@localhost:5432/testdb" \
  SUPABASE_URL="https://your-project.supabase.co" \
  uv run alembic upgrade head --sql
TEST_DATABASE_URL="postgresql+psycopg://test:test@127.0.0.1:54329/gym_tracker_test" \
  REDIS_TEST_URL="redis://127.0.0.1:6380/15" \
  uv run --extra test pytest -v
```

*(Note: verify migrations apply cleanly against a disposable PostgreSQL test DB as part of integration checks.)*

## Out of scope (defer to later features)

- Workout sessions, set logging, rest timer behavior, and workout history (**Feature 4**).
- Dip analysis, video capture, storage quotas, and async worker processing (**Features 5–6**).
- 1RM calculation endpoints (**Feature 7**).
- Custom program templates, template editing/copying, and progression rules.

## Suggested next step

1. Resolve the three open design decisions above (template contents, seeded movements including bench/deadlift, custom exercise edit/delete rules).
2. Create the `Ivan-Wong-SWE/exercise-catalog` branch (deciding whether to merge/rebase `Ivan-Wong-SWE/Security` `e9de7e18` and `Ivan-Wong-SWE/docs` `f3e52945` first).
3. Review the RLS policy approach with the user before implementing models, migration, routes, and tests.
