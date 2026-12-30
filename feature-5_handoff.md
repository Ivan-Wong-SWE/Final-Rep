# Feature 5 handoff: dip analysis and saved per-set results

## Goal

Implement delivery step 5 from [prd.md](prd.md): optional dip video analysis and saved analysis results for each workout set. Analysis status is `available`, `unavailable`, or `manual`; unavailable results need an explanation. Preserve the workout and other valid set results when a set's analysis is unreliable. Track primary and secondary joint angles and vertical hip travel. Rep speed is optional.

## Current status

Awaiting implementation and product/security decisions. Feature 4 is present on the current `Ivan-Wong-SWE/workout-sessions` branch. No Feature 5 code has been started. Create a separate branch following the `Owner/feature-name` convention before implementation.

`AGENTS.md` requires the owner to explain intended security behavior before security-related implementation. Confirm ownership and RLS expectations for analysis records and any video metadata. Existing API requests use the verified JWT UUID and `get_user_session(user_id)` transaction-local `app.user_id` context. Worker identity and worker RLS context are explicitly undecided in the PRD.

## Files changed

- `feature-5_handoff.md` — this handoff.
- `prd.md` — source requirements and delivery sequence; unchanged by this handoff.
- Feature 4 foundation available in the current branch includes `backend/app/models/workout.py`, `backend/app/workouts.py`, and migration `backend/alembic/versions/0003_workout_sessions.py`; these provide user-owned sessions and sets to attach analysis results to.

The worktree has unrelated uncommitted dependency, frontend login/test, handoff, and scratch/build files. Review `git status` before staging and keep those out of a Feature 5 change unless they are needed and reviewed.

## What failed

No Feature 5 checks have been run because implementation has not started. Feature 4's last reported verification was 55 backend tests passed and 4 skipped, 3 frontend tests passed, Ruff/Black/mypy passed, offline Alembic SQL generation passed, and the frontend build succeeded with existing warnings. The PostgreSQL integration checks were skipped because `TEST_DATABASE_URL` was not set.

## What comes next

1. Confirm ownership/RLS behavior for per-set analysis results and video metadata, and explain how any future worker may access them. Do not grant worker access until its identity and lifecycle are designed.
2. Resolve analysis contract details before implementation: exact fields and validity thresholds for primary/secondary angles and hip travel, unavailable explanations, and whether manual values are represented alongside status `manual` or with a separate data structure. Keep rep speed optional.
3. Decide the Feature 5 boundary for video input. PRD requires live or uploaded video but assigns storage quotas, asynchronous processing, retry/delete, and manual entry to Feature 6; keep those Feature 6 workflows out of this change unless the owner explicitly changes scope.
4. Create a separate Feature 5 branch, then implement per-set analysis persistence and focused tests, including negative ownership/bad-input cases for each new endpoint.
5. Run focused tests and relevant lint/type/migration checks; stop for owner review before Feature 6.

## Verification and manual checks

No Feature 5 verification has been run. Before review, apply migrations only to an isolated PostgreSQL test database and verify ownership/RLS isolation, status transitions, unavailable explanations, preservation of unrelated workout sets, and optional rep-speed handling. Record actual commands and results when implementation is complete.

## Suggested commit message

`feat: add per-set dip analysis results`
