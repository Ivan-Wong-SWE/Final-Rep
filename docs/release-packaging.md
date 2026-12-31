# Release Packaging and Deployment Guide

This guide covers the container packaging, release readiness checks, and deployment workflow introduced in Feature 9. Deployment automation (`.github/workflows/cd.yaml`) is intentionally kept separate from CI (`.github/workflows/ci.yaml`).

## Container Architecture

| Component | Build context | Runtime base | User | Port | Healthcheck |
| --- | --- | --- | --- | --- | --- |
| `backend` | `backend/` | `python:3.12-slim` | `appuser` (uid 10001) | `8000` (configurable via `PORT`) | TCP connect to `127.0.0.1:$PORT` |
| `migrate` | `backend/` | `python:3.12-slim` | `appuser` (uid 10001) | n/a (one-shot job) | Exits `0` after `alembic upgrade head` |
| `frontend` | `my-app/` | `nginx:1.27-alpine` | `nginx` (non-root) | `8080` | `GET /healthz` returning `200 ok` |
| `postgres` | local compose only | `postgres:16-alpine` | upstream default | internal `5432` | `pg_isready` |
| `redis` | local compose only | `redis:7-alpine` | upstream default | internal `6379` | `redis-cli ping` |

The backend liveness probe intentionally checks TCP readiness instead of calling an HTTP route, so health checks do not consume Redis rate-limit tokens or weaken `app/security.py`.

## Environment Variables

### Backend runtime variables

| Variable | Classification | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | **Secret** | SQLAlchemy PostgreSQL URL (`postgresql+psycopg://...`). Use `sslmode=require` on managed hosts. |
| `SUPABASE_URL` | Config | Project URL currently used to derive JWT issuer and JWKS URL. |
| `JWT_ISSUER` | Optional config | Explicit JWT issuer override if different from `${SUPABASE_URL}/auth/v1`. |
| `REDIS_URL` | **Secret** | Redis URL used for fail-closed rate limiting. |
| `CORS_ALLOWED_ORIGINS` | Config | Comma-separated exact allowed frontend origins (no wildcards). |
| `APP_NAME` | Optional config | FastAPI application title (default: `Gym Tracker API`). |
| `PORT` | Optional config | Listening port inside the backend container (default: `8000`). |

### Frontend build-time variables

These values are embedded in the static React bundle and must contain **only public client configuration** (never service-role keys or database secrets).

| Variable | Purpose |
| --- | --- |
| `REACT_APP_API_URL` | Public base URL of the backend API. |
| `REACT_APP_SUPABASE_URL` | Public Supabase project URL. |
| `REACT_APP_SUPABASE_KEY` | Public Supabase anon/publishable key. |

### CD environment secrets and variables

Configured per GitHub Environment (`staging`, `production`):

- Secrets: `DATABASE_URL`, `SUPABASE_URL`, `REDIS_URL`, `DEPLOY_WEBHOOK_URL`
- Variables: `CORS_ALLOWED_ORIGINS`, `REACT_APP_API_URL`, `REACT_APP_SUPABASE_URL`, `REACT_APP_SUPABASE_KEY`

The `deploy` and `rollback` jobs fail closed if required secrets are missing.

## Local Release Stack Verification

Run from the repository root in Bash:

```bash
docker compose up --build -d
docker compose ps
docker compose exec backend python -m app.release_check --json
curl -fsS http://127.0.0.1:3000/healthz
curl -sS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/docs
docker compose down -v
```

Expected results:
- `migrate` exits `0` (`Exited (0)`).
- `postgres`, `redis`, `backend`, and `frontend` report `healthy`.
- `app.release_check` exits `0` with all four checks passing (`configuration`, `database`, `migrations`, `redis`).
- Frontend `/healthz` returns `ok` (HTTP `200`).
- Backend `/docs` returns `404` when Redis is healthy (confirming interactive docs remain disabled; if Redis is unavailable the rate limiter returns `503`).

## Migration Rollout and Rollback

### Forward rollout

1. CI passes on `main`.
2. CD builds immutable `sha-<12-char-sha>` images for `backend` and `frontend`, runs an offline Alembic SQL smoke check inside the built backend image, and pushes both images to GHCR.
3. In the protected target environment, CD runs `alembic upgrade head` using the new backend image before triggering application rollout.
4. CD runs `python -m app.release_check --reject-placeholders --json` to confirm configuration, database reachability, migration head alignment, and Redis connectivity.
5. CD posts the immutable image references to `DEPLOY_WEBHOOK_URL` to roll out the selected hosting platform.

Use expand-and-contract migrations so a newly applied schema stays compatible with the previous application image during rollout and emergency rollback.

### Rollback

1. Dispatch `.github/workflows/cd.yaml` manually with `action=rollback`, the target `environment`, and the previously deployed immutable `image_tag` (for example, `sha-abc123456789`).
2. The workflow verifies both images exist in GHCR before calling `DEPLOY_WEBHOOK_URL` with `"action":"rollback"`.
3. Only run `alembic downgrade` manually after verifying data loss impact and backward compatibility.

## Open Decisions Before Production Cutover

- Select the hosting platform for backend, frontend, and future background worker services.
- Configure managed PostgreSQL/Supabase, managed Redis, and GitHub Environment approval rules/secrets.
- Decide the object storage vendor and durable queue/worker system (and worker RLS identity model) required by Feature 6 before enabling live video processing in production.
- Confirm whether `SUPABASE_URL` should be split into dedicated JWT issuer and JWKS URL settings.
- Fix pre-existing frontend ESLint warnings in `my-app/src/api_endpoint.ts` and `my-app/src/pages/exercise_history.tsx` in a separate frontend change, then switch `CI=false` back to `CI=true` in `my-app/Dockerfile`.
