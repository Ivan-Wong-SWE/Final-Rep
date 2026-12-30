# Feature 2 follow-up handoff

## Purpose

Complete the integration work that cannot be exercised until Gym Tracker has user-owned database tables and API endpoints. Feature 2's security foundation is already present on `Ivan-Wong-SWE/Security`. This handoff covers only the remaining integration and product-documentation work.

## Existing foundation

- `backend/app/security.py` verifies Supabase JWTs through the project's JWKS, requires the `authenticated` audience, normalizes the `sub` claim to a UUID, and exposes `current_user_id` and `owns_user` FastAPI dependencies.
- `backend/app/db.py` exposes `get_user_session(user_id)`, which sets transaction-local PostgreSQL `app.user_id` through a parameterized SQLAlchemy statement. The transaction scope clears the setting at transaction end, and context setup errors abort the dependency.
- `backend/app/main.py` applies a Redis token bucket dependency to FastAPI routes. Buckets are keyed by verified user UUID or client IP, start with capacity 30, and refill at 10 tokens per minute. Redis errors fail closed with HTTP 503.
- CORS allows exact origins listed in `CORS_ALLOWED_ORIGINS`, defaulting to `http://localhost:3000`. Interactive OpenAPI documentation is disabled.
- Frontend login no longer logs the Supabase URL or key.
- Focused security tests cover token validation, missing/invalid JWTs, correct and incorrect ownership, malformed user IDs, RLS context failure, CORS through the application factory, and Redis limit behavior. Optional integration tests verify PostgreSQL connection reuse and Redis burst/refill behavior when disposable service URLs are configured.

## Remaining work

1. **Apply auth and ownership to user-data routes when routes are introduced.** Require `current_user_id` for every authenticated operation. For routes containing a user UUID, use `owns_user` or an equivalent ownership-scoped query. Return no data for mismatched identities. Keep public routes explicit and limited to data that is genuinely public. This foundation still has no product endpoints.
2. **Use RLS context when user-owned tables are introduced.** Have each authenticated request acquire its database session through `get_user_session(authenticated_user_id)`. Do not accept the RLS identity from request bodies or query parameters. Add PostgreSQL RLS policies with each user-owned table in the feature that creates that table, using `app.user_id` as the transaction identity. The current foundation has no business tables.
3. **Complete: verify pooled connection behavior in PostgreSQL.** An integration test uses an isolated PostgreSQL database and a one-connection pool. It verifies identity visibility inside a transaction, clearing after commit and rollback on connection reuse, and aborting a protected test endpoint when context setup fails.
4. **Add endpoint-level security tests as product endpoints arrive.** Test missing/invalid JWT, correct owner, wrong owner, and malformed IDs where relevant. Assert response payloads do not expose another user's records. Current coverage uses test-only routes and adds no product endpoint.
5. **Complete: exercise Redis and CORS at service boundaries.** Lua bucket unit tests remain. An opt-in disposable Redis integration test checks the 30-token burst and refill behavior. HTTP tests exercise allowed and disallowed origins through the application factory without mutating middleware internals. Redis failure returns HTTP 503 in unit coverage.
6. **Complete: reconcile PRD decisions.** The PRD records Supabase JWT/JWKS, UUID identity, transaction-scoped RLS context, failure-closed behavior, unresolved worker identity, and `SUPABASE_URL` as a temporary issuer/JWKS source.
7. **Complete: run delivery checks.** Backend pytest passes, the offline migration check passes with placeholder settings, and frontend tests and production build pass. No backend lint/format configuration or GitHub Actions workflow exists. Keep changes uncommitted for owner review unless separately authorized.

## Acceptance criteria for the follow-up

- Every user-data endpoint authenticates the requester and constrains database reads and writes to that requester's UUID.
- RLS identity comes only from a verified JWT and is scoped to one transaction on a pooled connection.
- A failed identity setup aborts the protected request before user data is queried.
- PostgreSQL integration tests prove context isolation across reused connections using an isolated test target.
- Each new user-data endpoint has positive and negative pytest coverage, including wrong-owner access.
- Redis rate limit behavior is verified for full-burst and refill cases, and the API returns 503 when Redis is unavailable.
- CORS integration tests show that only explicitly configured application origins receive allow-origin approval.
- PRD open questions reflect the decisions already made and retain unresolved worker identity as a later design item.

## Boundaries

- Do not add later PRD features such as exercise catalogs, workout sessions, video processing, or progress calculations as part of this follow-up.
- Do not connect to or mutate a real database. Use an isolated test database/schema with test-only credentials for integration checks.
- Do not commit or alter commit history without explicit approval.
- Do not implement background-worker authorization until its identity and lifecycle are designed.
