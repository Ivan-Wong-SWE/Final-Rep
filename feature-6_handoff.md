# Feature 6 handoff: video workflows and processing

## Goal

Implement PRD Feature 6: live/uploaded video limits, per-user storage quotas, atomic reservation and reconciliation, queued processing and timeout, one active attempt per video, retry/delete/manual-analysis workflows, and PR/previous-session slots.

## Current status

**Awaiting implementation and product/security decisions.** No Feature 6 backend implementation has started. The current branch is `Ivan-Wong-SWE/exercise-analysis`. `AGENTS.md` requires a new `Owner/feature-name` branch before implementation and an owner explanation of intended security behavior before security-related code.

The worktree has unrelated pre-existing edits and untracked files. Review `git status` before staging future work; their authorship is uncertain.

## Files changed

- `feature-6_handoff.md` — this handoff only.

## What failed

- An initial PowerShell pytest invocation failed while removing `backend/.venv/lib64` (`Access is denied`). Running with Bash and the frozen lockfile succeeded.
- A run without service URLs had 5 skipped integration tests. The full run below used temporary PostgreSQL and Redis services and had no skips or deprecation warnings.

## What comes next

1. Decide object storage, durable queue/worker and abandonment handling, worker identity/RLS context, atomic claim/lease recovery, replacement behavior when quota cannot fit, and live-video retention.
2. Confirm intended ownership and security behavior with the owner before implementation.
3. Create a Feature 6 branch and implement only this feature, with tests for success, failure, retry, deletion, quotas, ownership, and concurrent attempts. Wait for review before Feature 7.

## Verification and manual checks

From `backend/`, with disposable PostgreSQL and Redis URLs:

```bash
TEST_DATABASE_URL='postgresql+psycopg://test:test@127.0.0.1:54329/gym_tracker_test' \
REDIS_TEST_URL='redis://127.0.0.1:6380/15' \
uv run --frozen --extra test pytest -q -W error::DeprecationWarning
```

Current-code result: **83 passed, 0 skipped**, exit code 0. Deprecation warnings were errors. Temporary PostgreSQL 16 and Redis 7 containers were stopped after the run. Feature 6 behavior has not been manually checked because it is not implemented.

## Suggested commit message

`feat: add video storage and processing workflows`
