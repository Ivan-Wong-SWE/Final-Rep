# Feature 8 handoff: later-release movement rules and custom programs

## Goal

Record the PRD's later-release scope: additional movement pose rules followed by custom programs. The PRD also lists several movements as Feature 5 analysis scope, so confirm the first-release versus later-release boundary before expanding analysis.

## Current status

**Awaiting scope clarification and implementation.** No Feature 8 backend implementation has started. Features 6 and 7 are earlier delivery steps and should be completed and reviewed before this work. `AGENTS.md` requires a separate `Owner/feature-name` branch for each feature and one reviewed feature at a time.

The current checkout is on `main`, which is 102 commits behind `origin/main`. It also contains pre-existing untracked project files and directories, including `backend/`, `.agents/`, `.act-artifacts/`, and `my-app/build/`; authorship is uncertain. Review `git status` before staging future work.

## Files changed

- `feature-8_handoff.md` — this handoff only.

## What failed

- The existing Feature 8 handoff record reports that an initial PowerShell pytest invocation failed while removing `backend/.venv/lib64` (`Access is denied`). Running with Bash and the frozen lockfile succeeded.
- A run without service URLs had 5 skipped integration tests. The recorded full current-code run used temporary PostgreSQL and Redis services and had no skips or deprecation warnings.

## What comes next

1. Complete and review Features 6 and 7 first.
2. Reconcile the PRD's Feature 5 movement list with its Feature 8 later-release pose-rules statement.
3. Confirm custom-program scope and rules separately; the PRD excludes custom template editing/copying and progression from the first release, with progression requiring separate explicit confirmation.
4. Create a separate Feature 8 branch after scope is agreed, then add focused tests and wait for review.

## Verification and manual checks

The existing Feature 8 handoff records this command from `backend/`, with disposable PostgreSQL and Redis URLs:

```bash
TEST_DATABASE_URL='postgresql+psycopg://test:test@127.0.0.1:54329/gym_tracker_test' \
REDIS_TEST_URL='redis://127.0.0.1:6380/15' \
uv run --frozen --extra test pytest -q -W error::DeprecationWarning
```

Recorded result: **83 passed, 0 skipped**, exit code 0, with deprecation warnings treated as errors. Temporary PostgreSQL 16 and Redis 7 containers were stopped after that run. This command was not rerun in the current checkout. Feature 8 behavior has not been manually checked because it is not implemented.

## Suggested commit message

`feat: add later-release movement and program support`
