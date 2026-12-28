# Final-Rep (Streetlifting Tracker)

Final-Rep is a streetlifting workout tracker that combines dependable workout logging and history review with optional dip video analysis. For full product requirements, open questions, and testing strategy, see [prd.md](prd.md).

## First Release Scope

### Workout Tracking
- Authenticated users can access only their own data.
- Premade workout templates and seeded **muscle up**, **pull-up/chin-up**, **dip**, and **squat** movements.
- Private custom exercises classified as `calisthenics` or `weights`.
- Set logging with exercise, reps, weight, and RPE.
- Configurable default rest timer with per-exercise overrides, started after each set and adjustable in 30-second increments or skippable.
- Workout history retrieval and review.

### Optional Dip Video Analysis
- Record live video or upload a video for optional dip analysis.
- Per-set analysis status enum:
  - `available` — valid analysis results.
  - `unavailable` — invalid or unreliable analysis, with an explanation. Does not discard the workout or other valid set results.
  - `manual` — all analysis values for that set were entered manually.
- Focuses on primary and secondary joint angles and vertical hip travel (rep speed/velocity tracking is optional).
- Manual entry supports rep count, ROM-pass count, set weight, RPE, elbow and shoulder angles, vertical hip travel, rep speed, and form feedback.
- Only analysis-validated reps count as valid reps; manually entered values do not establish rep validity.
- Users can exclude manual data from progress calculations, including 1RM and future ML.
- On analysis failure or timeout, workouts and videos are retained so users can retry, delete, or enter manual values.
- A video can have only one active analysis attempt at a time.

### Video & Processing Limits
- Separate limits of **10 live** and **10 uploaded** videos per user. When the upload limit is full, the oldest regular upload is replaced per the final quota behavior.
- **10 GB** total storage per user: **2 GB** each for muscle up, pull-up/chin-up, dip, and squat, plus **2 GB** shared by other exercises. PR and previous-session videos count against the relevant lift quota.
- Atomic reservation of declared upload size before object storage writes, released on failure/abandonment and reconciled against actual stored size.
- Maximum video duration: **2 minutes**.
- Processing states: `queued`, `processing`, `complete`, or `failed` (30-minute maximum, no completion-time promise).
- One all-time PR slot and one previous-session comparison slot.

### Progress Calculations (1RM)
- **Standard Epley** for squat, bench, and deadlift.
- **Modified Epley** for muscle up, pull-up/chin-up, and dip.
- For calisthenics, the formula is applied to `bodyweight + external load`, then `bodyweight` is subtracted to display estimated external 1RM. Custom exercise classification determines the load model.

### Excluded from First Release
- Pose analysis for bench, deadlift, and other movements beyond dip (1RM calculations for bench and deadlift remain in scope).
- Custom program templates, template editing, or copying.
- Progression rules (require separate explicit confirmation).
- ML-based analysis and progression recommendations (the manual-data exclusion preference is preserved for future ML).

## Tech Stack & Repository Layout

- **Frontend (`my-app/`):** Existing React application.
- **Backend (`backend/`):** FastAPI, SQLAlchemy, Alembic, PostgreSQL/Supabase, and Redis. See [backend/README.md](backend/README.md) for setup, migrations, and verification instructions.
- **Prototype (`project_mvp/`):** Early pose-tracking/MVP prototype scripts (not yet wired into the web API or saved analysis contract).

## Auth & Security Overview

- Supabase is the selected auth provider. API JWTs are verified against the project JWKS with the `authenticated` audience, and the verified UUID `sub` identifies the user.
- Authenticated database requests set transaction-local PostgreSQL `app.user_id` context via `get_user_session`, cleared when the transaction ends; context-setting failures abort the request.
- Per-user (or per-IP for unauthenticated requests) rate limiting is enforced via Redis and fails closed if Redis is unavailable.
- Secrets and credentials are read from environment variables and never committed.

## Delivery Sequence

1. Backend foundation, data model, migrations, and connectivity.
2. Authentication, ownership enforcement, RLS context, rate limits, and API security controls.
3. Exercise catalog, custom exercises, and premade templates.
4. Workout sessions, set logging, timers, and history.
5. Dip analysis and saved per-set results.
6. Video capture/storage quotas, asynchronous processing, retry/delete, and manual entry.
7. 1RM estimates.
8. Later release: additional movement pose rules, then custom programs (progression rules separately gated).
9. Release packaging: Docker/container configuration (if needed), deployment automation, and release checks.

## Testing & Quality

- Backend tests use `pytest` against an isolated test database or schema with mocked external services where practical; every new endpoint includes at least one negative test case.
- Frontend changes are covered with the existing React test setup in `my-app/`.
- See [backend/README.md](backend/README.md#security-integration-tests) for running backend unit and integration tests.
