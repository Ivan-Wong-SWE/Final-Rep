# Feature 2 implementation handoff

## Goal

Implement the Feature 2 follow-up described in [`feature-2-handoff.md`](feature-2-handoff.md): complete auth and ownership test coverage, verify RLS context isolation and Redis/CORS service boundaries, reconcile the PRD, and run delivery checks. The user requested an app factory and endpoint-level tests, with no new product endpoints.

## Current status

Feature 2 follow-up is complete on `Ivan-Wong-SWE/Security`. No product endpoints or business tables were added. Endpoint authorization checks use routes created only in tests; `backend/rate_limit_smoke.py` exposes a separate local-only probe for a bounded Burp rate-limit check.

Changes remain uncommitted for owner review, as required by `AGENTS.md`. Product user-data routes and table-specific RLS policies remain for the features that introduce those resources.

## Files changed

The Feature 2 worktree includes these files. Some foundation edits were already present when the work resumed; the list is the complete Feature 2 change set, not a claim that every line was authored in the final pass.

- `backend/.env.example` — add Supabase and Redis environment placeholders.
- `backend/README.md` — document auth/rate-limit/CORS behavior, offline checks, integration-test configuration, and the local Burp probe.
- `backend/app/config.py` — add Supabase, Redis, CORS, and JWT issuer settings.
- `backend/app/db.py` — add transaction-local PostgreSQL user context setup.
- `backend/app/main.py` — add `create_app(settings)`, CORS middleware, disabled docs, and the global rate-limit dependency.
- `backend/app/security.py` — implement Supabase JWT verification, ownership dependency, and Redis token bucket.
- `backend/pyproject.toml`, `backend/uv.lock` — add security and test dependencies.
- `backend/rate_limit_smoke.py` — provide a localhost-only probe route for a controlled Burp test.
- `backend/tests/test_security.py` — cover JWT and ownership behavior, RLS setup failures, CORS, Redis failure and burst/refill behavior, plus optional PostgreSQL and Redis integration tests.
- `feature-2-handoff.md` — record completed work and future route/table-dependent work.
- `prd.md` — record resolved Supabase identity and RLS-context decisions; retain worker identity as a later design question.
- `my-app/package.json`, `my-app/src/setupTests.ts`, `my-app/src/App.test.tsx` — make Jest work with the installed React Router 7 package and update the stale starter assertion to test the dashboard redirect.
- `my-app/src/pages/login.tsx` — remove logging of Supabase credentials.

## What failed

No checks remain failed. Earlier frontend Jest attempts could not resolve React Router 7 through the CRA 5/Jest 27 resolver and the starter test expected removed template content. A test-only module mapping, `TextEncoder`/`TextDecoder` setup, and current dashboard assertion resolved those failures.

The passing run still reports a Starlette `TestClient` deprecation warning. The frontend build reports existing unused-import and React hook dependency warnings. No backend lint/format configuration or GitHub Actions workflow is present.

## What comes next

Feature 3 in the PRD is the exercise catalog, custom exercises, and premade templates. Before implementing it, settle the premade template contents and custom exercise lifecycle rules. When that feature is requested, create its branch per `AGENTS.md`, add user ownership and table-specific RLS with the user-owned tables, and add endpoint tests. Do not start Feature 3 as part of this handoff.

## Verification and manual checks

- Backend with disposable PostgreSQL and Redis: `pytest` — **20 passed**. The PostgreSQL test uses a one-connection pool and verifies context reset after commit and rollback; Redis tests verify a 30-token burst and refill.
- Offline migration generation with placeholder settings: `alembic upgrade head --sql` — passed; it emits only the Alembic version table and initial revision.
- Frontend: `npm test -- --watchAll=false` — **1 passed**; `npm run build` — passed with the warnings listed above.
- `git diff --check` — passed.
- For a manual Burp check, configure a disposable local Redis instance plus test-only `DATABASE_URL`, placeholder `SUPABASE_URL`, and `REDIS_URL`; run `uv run python rate_limit_smoke.py`. In Burp Intruder, target only `127.0.0.1:8001/__test/rate-limit`, use one thread and no delay, and send 31 sequential requests in under six seconds. Expect 30 HTTP 200 responses followed by HTTP 429. Stop after this bounded burst; do not run a high-volume flood.
- Check CORS with allowed and disallowed `Origin` values, and confirm `/docs`, `/redoc`, and `/openapi.json` return 404.

## Suggested commit message

`feat(security): add auth ownership and service-boundary tests`
