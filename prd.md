# Streetlifting Tracker PRD

## Purpose

Streetlifters need a reliable way to log workouts and track progress, with dip analysis focused on primary and secondary joint angles and vertical hip travel. The first release combines dependable workout logging and review with optional dip video analysis. Velocity tracking is optional.

## Users and needs

- Streetlifters who want to complete workouts and review their saved training history.
- Users who want dip analysis for joint angles and hip travel, while retaining the workout and valid results if analysis is unreliable.

## Goals and success criteria

- Users can reliably complete and review their own workouts.
- Dip video analysis is optional and reports per-set results, including primary and secondary joint angles and hip travel.
- Unreliable measurements are marked unavailable with an explanation; valid results and workout data remain available.
- Analysis-validated reps are distinguishable from user-entered rep counts.
- Manual analysis data can be excluded from progress calculations.

## First release requirements

### Workout tracking

- Users authenticate and access only their own user data.
- Premade workout templates and seeded muscle up, pull-up/chin-up, dip, and squat movements are available.
- Users can create private custom exercises and classify them as calisthenics or weights.
- Users can record exercise, reps, weight, and RPE in workout sets.
- A configurable default rest timer supports per-exercise overrides. It starts after each set and can be skipped or adjusted in 30-second increments.
- Users can retrieve and review workout history.

### Exercise analysis

- Movement analysis is optional and supports muscle up, pull-up/chin-up, dip, squat, and bench press using FinalRep and IPF rulebooks. Users can record live video or upload a video for analysis.
- Each supported set has its own analysis status enum: `available` (valid analysis), `unavailable` (invalid or unreliable analysis), or `manual` (all analysis values for that set were entered manually), plus an `include_in_progress` flag to include or exclude entries when plotting progress graphs.
- An unavailable status includes both a reason code and a human-readable explanation (for example, missing required joints or model confidence below threshold). It is excluded from progress calculations and does not discard the workout or other valid set results.
- Analysis focuses on primary and secondary joint angles, with vertical hip travel required for pull-up/chin-up and dip. Rep speed/velocity tracking is optional.
- Manual entry supports the listed analysis fields in the same analysis table, using `status = manual` and an explicit progress-inclusion flag. Users enter weight, RPE, and rep count as workout values.
- Only analysis-validated reps count as valid reps. Manually entered values do not establish rep validity.
- Users can exclude manual data from progress calculations, including ML and 1RM calculations.
- On analysis failure or timeout, retain the workout and video. Users can retry, delete, or enter manual analysis.
- A video can have only one active analysis attempt at a time.

### Video and processing limits

- Live and uploaded videos have separate limits of 10 items per user. When the upload limit is full, replace the oldest regular upload according to the final quota behavior.
- Total video storage is limited to 10 GB per user: 2 GB each for muscle up, pull-up/chin-up, dip, and squat, with the remaining 2 GB shared by other exercises. PR and previous-session videos count against the relevant lift quota.
- Reserve declared upload size atomically before object storage writes, release reservations on failure or abandonment, and reconcile against actual stored size.
- Videos are limited to two minutes. Processing states are queued, processing, complete, or failed; processing has a 30-minute maximum and no completion-time promise.
- Keep one all-time PR and one previous-session comparison slot.

### Progress calculations

- Use standard Epley for squat, bench, and deadlift, and modified Epley for muscle up, pull-up/chin-up, and dip.
- For calisthenics, apply the formula to bodyweight plus external load, then subtract bodyweight to show estimated external 1RM. Custom exercise classification selects the load model.

## Excluded from first release

- Pose analysis for deadlift. Deadlift 1RM calculations remain in the first release, without video capture or pose-based form analysis.
- Custom program templates and template editing or copying.
- Progression rules; require separate explicit confirmation before adding them.
- ML-based analysis and progression recommendations. Preserve the manual-data exclusion choice for future ML.

## User stories

- As a streetlifter, I want to complete a premade workout and record my sets so I can reliably track training.
- As a streetlifter, I want to review my workout history so I can see what I completed.
- As a dip trainee, I want optional video analysis of joint angles and hip travel so I can review my movement.
- As a user whose video is partly unreliable, I want unavailable measurements explained while other valid set results and workout data are retained.
- As a user, I want to enter missing analysis metrics manually and exclude manual values from progress calculations.

## Product boundaries and assumptions

- Frontend is the existing React app in `my-app/`; backend will use FastAPI with SQLAlchemy and PostgreSQL/Supabase.
- `hashcat/` and `john/` repositories are outside this product.
- The existing `mediapipe_mvp/` code is a prototype and does not yet provide the required web API or saved analysis contract.
- Security implementation requires the product owner to explain the intended security behavior before implementation, as specified in `AGENTS.md`.

## Open questions for product/design review

- Feature 2 uses SUPABASE_URL as a temporary source for the Supabase issuer and JWKS URL. Revisit this configuration in a later stage and decide whether to use dedicated issuer and JWKS settings.
- Supabase is the selected auth provider. API JWTs are verified against the project JWKS with the `authenticated` audience, and the verified UUID `sub` is the user identity. The issuer and JWKS URL currently derive from `SUPABASE_URL`; revisit whether to configure them separately.
- For authenticated API requests, establish `app.user_id` from the verified UUID using transaction-local PostgreSQL context through `get_user_session`. The setting is cleared when the transaction ends, and a context-setting failure aborts the request. Each user-owned table must add RLS policies using this context when that table is introduced.
- Workers do not yet have an identity model. Design worker identity, lifecycle, and RLS context separately before granting workers access to user data.
- Which object-storage vendor should be used?
- Which durable queue/worker system will process videos, and how will abandoned jobs be handled?
- What atomic claim/lease and recovery behavior will enforce one active attempt per video?
- If an upload replacement cannot fit within quota, should the existing video remain, or should replacement proceed anyway?
- How long should live videos be retained?
- What modified Epley coefficient, bodyweight source, rounding, and minimum inputs should apply?
- What exact fields and thresholds define primary/secondary joint angle and hip-travel validity, and how should missing values be explained?
- What are the premade template contents and custom exercise lifecycle rules?

## Testing and delivery quality plan

- Each feature includes focused automated tests for its behavior and regression coverage for affected existing behavior. New API endpoints have pytest coverage, including at least one negative case.
- Backend tests use pytest and a dedicated test database or isolated test schema. Tests never use or mutate production data. Apply migrations to the test database as part of relevant integration checks.
- Frontend changes include tests for affected components and user flows using the existing React test setup.
- Video analysis, storage, and background processing changes include unit tests for failure and retry behavior, mocking external services where practical, plus integration checks for configured service boundaries.
- Before a feature is complete, run its focused tests and relevant lint, type, and build checks. Record commands and results in its review summary. Run the full available suite before first release and after broad changes.
- Add GitHub Actions CI early (`.github/workflows/ci.yaml`). On pull requests and pushes to `main`, run the pipeline jobs:
  - `lint-and-type-check`: Python 3.12 with `uv`, `ruff check app tests`, `black --check --target-version py312 app tests`, and `mypy app`.
  - `test`: offline Alembic migration check (`alembic upgrade head --sql`), `pytest` with `coverage`, and XML coverage report artifact upload.
  - `build`: build the backend package (`python -m build`) after lint/type-check and tests pass, and upload `backend/dist`.
  - Extend the workflow with ephemeral PostgreSQL/Redis integration checks and frontend tests/build as those checks become ready. All CI checks must pass before changes are merged to `main`.
- Keep deployment automation separate from CI. Add CD after the hosting environment, secrets handling, migration rollout, and rollback process are decided. Deploy only after CI passes and use environment-managed credentials.
- Defer Docker and container deployment files until the end of the first release, after the app, worker, and hosting topology are established. Docker is not required for local development or CI before then.

## Delivery sequence

1. Backend foundation, data model, migrations, and connectivity.
2. Authentication, ownership enforcement, RLS context, rate limits, and API security controls.
3. Exercise catalog, custom exercises, and premade templates.
4. Workout sessions, set logging, timers, and history.
5. Per-set exercise analysis (muscle up, pull-up/chin-up, dip, squat, and bench press using FinalRep/IPF rulebooks), saved results, status/progress-inclusion flags, and manual/unavailable handling.
6. Video capture/storage quotas, asynchronous processing, and retry/delete workflows. Break this into small reviewed changes.
7. 1RM estimates.
8. Later release: additional movement pose rules, then custom programs. Progression remains separately gated.
9. Release packaging: add Docker/container configuration if required by the selected hosting platform, then finalize deployment automation and release checks.

Each delivery step is a separate reviewable feature. The implementer should agree on the open design details, implement one feature, and wait for review before continuing. Proposed branches, file lists, and commit-message suggestions from the former `feature-todo.md` are implementation planning details and can be added after the PRD is approved.

## Source

Product and technical constraints were derived from `handoff.md` and the user decisions recorded during planning. PRD structure follows [Atlassian's product requirements guidance](https://www.atlassian.com/agile/product-management/requirements), which emphasizes purpose, user needs, goals, assumptions, stories, questions, and explicit out-of-scope items.
