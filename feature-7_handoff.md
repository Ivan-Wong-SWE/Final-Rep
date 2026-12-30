# Feature 7 handoff: 1RM estimates

## Goal

Implement PRD Feature 7. Use standard Epley for squat, bench, and deadlift; modified Epley for muscle up, pull-up/chin-up, and dip. For calisthenics, calculate from bodyweight plus external load and display estimated external 1RM after subtracting bodyweight. Respect the user's manual-data progress inclusion setting.

## Current status

**Awaiting product decisions and implementation.** No Feature 7 backend implementation has started. Feature 6 is the preceding delivery step and should be completed and reviewed first. `AGENTS.md` requires a separate `Owner/feature-name` branch for each feature and one reviewed feature at a time.

The worktree has unrelated pre-existing edits and untracked files. Review `git status` before staging future work; their authorship is uncertain.

## Files changed

- `feature-7_handoff.md` — this handoff only.

## What failed

- An initial PowerShell pytest invocation failed while removing `backend/.venv/lib64` (`Access is denied`). Running with Bash and the frozen lockfile succeeded.
- A run without service URLs had 5 skipped integration tests. The full current-code run below used temporary PostgreSQL and Redis services and had no skips or deprecation warnings.

## What comes next

1. Complete and review Feature 6 first.
2. Decide the modified Epley coefficient, bodyweight source, rounding, and minimum valid inputs.
3. Create a separate Feature 7 branch, implement the calculation, and cover movement classifications, manual-data exclusion, invalid inputs, and edge cases with tests. Wait for review before Feature 8.

## Verification and manual checks

From `backend/`, with disposable PostgreSQL and Redis URLs:

```bash
TEST_DATABASE_URL='postgresql+psycopg://test:test@127.0.0.1:54329/gym_tracker_test' \
REDIS_TEST_URL='redis://127.0.0.1:6380/15' \
uv run --frozen --extra test pytest -q -W error::DeprecationWarning
```

Current-code result: **83 passed, 0 skipped**, exit code 0. Deprecation warnings were errors. Temporary PostgreSQL 16 and Redis 7 containers were stopped after the run. Feature 7 behavior has not been manually checked because it is not implemented.

## Suggested commit message

`feat: add 1RM estimates`
