"""Unit, API, RLS, quota, and concurrency tests for Feature 6 video workflows."""

import os
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1/test_only"
)
os.environ.setdefault("SUPABASE_URL", "https://project.example.test")

from app import db, security
from app.config import Settings
from app.main import create_app
from app.models.analysis import AnalysisStatus, SetAnalysis
from app.models.video import (
    GB_BYTES,
    MAX_PROCESSING_SECONDS,
    QUOTA_BUCKET_BYTES,
    TOTAL_QUOTA_BYTES,
    ProcessingStatus,
    Video,
    VideoAnalysisAttempt,
    VideoSlotType,
    VideoSource,
    VideoUploadStatus,
    quota_bucket_for_exercise,
)
from app.models.workout import WorkoutSession, WorkoutSet
from app.video_processing import (
    claim_attempt,
    complete_attempt,
    fail_attempt,
    heartbeat_attempt,
    timeout_expired_attempts,
)
from app.video_storage import (
    QueueEnqueueError,
    StorageError,
    StorageObjectNotFoundError,
    UploadTarget,
)
from app.videos import (
    get_object_storage,
    get_processing_queue,
    user_session,
)

USER_ID = "0f2a6a17-a5cf-4e84-a635-33b201c01d4a"
OTHER_USER_ID = "82e1b08f-4be8-4c8f-9e82-9e4ac86b702f"
BEARER = {"Authorization": "Bearer valid"}
OTHER_BEARER = {"Authorization": "Bearer other"}
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

WORKOUT_ID = UUID("3aa2a6b5-0243-4536-b929-d10c2254d064")
SET_ID = UUID("3672daab-a59a-409a-a114-79572ca48994")
DEADLIFT_SET_ID = UUID("3672daab-a59a-409a-a114-79572ca48995")
BENCH_SET_ID = UUID("3672daab-a59a-409a-a114-79572ca48996")
DIP_ID = UUID("5f000003-0000-4000-8000-000000000003")
SQUAT_ID = UUID("5f000004-0000-4000-8000-000000000004")
BENCH_ID = UUID("5f000005-0000-4000-8000-000000000005")
DEADLIFT_ID = UUID("5f000006-0000-4000-8000-000000000006")
MUSCLE_UP_ID = UUID("5f000001-0000-4000-8000-000000000001")
PULL_UP_ID = UUID("5f000002-0000-4000-8000-000000000002")


class FakeStorage:
    def __init__(self, *, fail_delete: bool = False) -> None:
        self.objects: dict[str, int] = {}
        self.deleted_keys: list[str] = []
        self.fail_delete = fail_delete

    @property
    def is_configured(self) -> bool:
        return True

    def create_upload_target(
        self, object_key: str, *, content_type: str, max_bytes: int
    ) -> UploadTarget:
        return UploadTarget(
            object_key=object_key,
            upload_url=f"https://storage.example.test/{object_key}",
            method="PUT",
            expires_in_seconds=900,
        )

    def head_size(self, object_key: str) -> int:
        if object_key not in self.objects:
            raise StorageObjectNotFoundError(object_key)
        return self.objects[object_key]

    def delete(self, object_key: str) -> None:
        if self.fail_delete:
            raise StorageError("storage delete error")
        self.deleted_keys.append(object_key)
        self.objects.pop(object_key, None)


class FakeQueue:
    def __init__(self, *, fail: bool = False) -> None:
        self.enqueued: list[tuple[UUID, UUID, UUID]] = []
        self.fail = fail

    @property
    def is_configured(self) -> bool:
        return True

    def enqueue(self, attempt_id: UUID, *, video_id: UUID, owner_id: UUID) -> None:
        if self.fail:
            raise QueueEnqueueError("queue unavailable")
        self.enqueued.append((attempt_id, video_id, owner_id))


def _make_pg_engine():
    assert TEST_DATABASE_URL is not None
    return create_engine(TEST_DATABASE_URL, pool_size=8, max_overflow=4)


def _setup_pg_test_env(monkeypatch, *, storage=None, queue=None):
    from alembic.config import Config

    import app.config as app_config
    from alembic import command

    assert TEST_DATABASE_URL is not None
    monkeypatch.setattr(app_config.settings, "database_url", TEST_DATABASE_URL)
    command.upgrade(Config("alembic.ini"), "head")

    engine = _make_pg_engine()
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db, "SessionLocal", session_factory)

    # Map Bearer tokens to distinct users for ownership tests.
    def fake_verify(token: str) -> str:
        if token == "valid":
            return USER_ID
        if token == "other":
            return OTHER_USER_ID
        raise ValueError("bad token")

    monkeypatch.setattr(security, "verified_user_id", fake_verify)

    setup = engine.connect()
    setup.execute(
        text(
            "DO $$ BEGIN "
            "CREATE ROLE video_rls_tester; "
            "EXCEPTION WHEN duplicate_object THEN NULL; "
            "END $$"
        )
    )
    setup.execute(
        text(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON "
            "workout_sessions, workout_sets, set_analyses, "
            "user_storage_quotas, videos, video_analysis_attempts "
            "TO video_rls_tester"
        )
    )
    setup.execute(text("GRANT SELECT ON exercises TO video_rls_tester"))
    setup.commit()
    setup.close()

    def override_user_session(
        uid: str = USER_ID,
    ) -> Generator[Session, None, None]:
        with session_factory() as s, s.begin():
            s.execute(
                text("SELECT set_config('app.user_id', :user_id, true)"),
                {"user_id": uid},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            yield s

    app = create_app(
        Settings(
            database_url=TEST_DATABASE_URL,
            supabase_url="https://project.example.test",
        )
    )

    async def allow_rate_limit() -> None:
        return None

    app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    if storage is not None:
        app.dependency_overrides[get_object_storage] = lambda: storage
    if queue is not None:
        app.dependency_overrides[get_processing_queue] = lambda: queue

    # Respect caller's Bearer token when opening RLS-scoped session.
    def dep_session(credentials=None):
        token = credentials.credentials if credentials else "valid"
        uid = fake_verify(token)
        yield from override_user_session(uid)

    from typing import Annotated

    from fastapi import Depends

    def fastapi_dep_session(
        uid: Annotated[str, Depends(security.current_user_id)],
    ) -> Generator[Session, None, None]:
        yield from override_user_session(uid)

    app.dependency_overrides[user_session] = fastapi_dep_session
    return app, engine, session_factory


def _cleanup_pg_user_data(engine) -> None:
    cleanup = engine.connect()
    for uid in (USER_ID, OTHER_USER_ID):
        cleanup.execute(
            text("SELECT set_config('app.user_id', :owner_id, false)"),
            {"owner_id": uid},
        )
        cleanup.execute(
            text("DELETE FROM video_analysis_attempts WHERE owner_id = :owner_id"),
            {"owner_id": uid},
        )
        cleanup.execute(
            text("DELETE FROM videos WHERE owner_id = :owner_id"),
            {"owner_id": uid},
        )
        cleanup.execute(
            text("DELETE FROM user_storage_quotas WHERE owner_id = :owner_id"),
            {"owner_id": uid},
        )
        cleanup.execute(
            text("DELETE FROM set_analyses WHERE owner_id = :owner_id"),
            {"owner_id": uid},
        )
        cleanup.execute(
            text("DELETE FROM workout_sets WHERE owner_id = :owner_id"),
            {"owner_id": uid},
        )
        cleanup.execute(
            text("DELETE FROM workout_sessions WHERE owner_id = :owner_id"),
            {"owner_id": uid},
        )
    cleanup.execute(
        text(
            "DO $$ BEGIN DROP ROLE video_rls_tester; "
            "EXCEPTION WHEN OTHERS THEN NULL; END $$"
        )
    )
    cleanup.commit()
    cleanup.close()


def _seed_workouts(session_factory) -> None:
    with session_factory() as s, s.begin():
        s.execute(
            text("SELECT set_config('app.user_id', :owner_id, true)"),
            {"owner_id": USER_ID},
        )
        s.execute(text("SET LOCAL ROLE video_rls_tester"))
        s.add(WorkoutSession(id=WORKOUT_ID, owner_id=UUID(USER_ID)))
        s.flush()
        s.add(
            WorkoutSet(
                id=SET_ID,
                workout_id=WORKOUT_ID,
                owner_id=UUID(USER_ID),
                exercise_id=DIP_ID,
                position=1,
                reps=5,
                weight=Decimal("20.00"),
                rpe=Decimal("8.5"),
                exercise_name="Dip",
            )
        )
        s.add(
            WorkoutSet(
                id=BENCH_SET_ID,
                workout_id=WORKOUT_ID,
                owner_id=UUID(USER_ID),
                exercise_id=BENCH_ID,
                position=2,
                reps=5,
                weight=Decimal("100.00"),
                rpe=Decimal("8.0"),
                exercise_name="Bench Press",
            )
        )
        s.add(
            WorkoutSet(
                id=DEADLIFT_SET_ID,
                workout_id=WORKOUT_ID,
                owner_id=UUID(USER_ID),
                exercise_id=DEADLIFT_ID,
                position=3,
                reps=5,
                weight=Decimal("160.00"),
                rpe=Decimal("9.0"),
                exercise_name="Deadlift",
            )
        )
        s.flush()


# --- Pure unit tests (no DB required) ---


def test_quota_bucket_mapping():
    assert quota_bucket_for_exercise("muscle-up") == "muscle-up"
    assert quota_bucket_for_exercise("pull-up-chin-up") == "pull-up-chin-up"
    assert quota_bucket_for_exercise("dip") == "dip"
    assert quota_bucket_for_exercise("squat") == "squat"
    assert quota_bucket_for_exercise("bench-press") == "other"
    assert quota_bucket_for_exercise("deadlift") == "other"
    assert quota_bucket_for_exercise("custom-ring-dip") == "other"
    assert QUOTA_BUCKET_BYTES == 2 * GB_BYTES
    assert TOTAL_QUOTA_BYTES == 10 * GB_BYTES


def test_unauthenticated_and_malformed_uuid_rejected(monkeypatch):
    app = create_app(
        Settings(
            database_url="postgresql+psycopg://test:test@localhost/test_only",
            supabase_url="https://project.example.test",
        )
    )

    async def allow_rate_limit() -> None:
        return None

    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)
    app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    app.dependency_overrides[user_session] = lambda: None

    client = TestClient(app)
    assert client.get("/videos/quota").status_code == 401
    assert client.get("/videos/not-a-uuid", headers=BEARER).status_code == 404
    assert client.post("/videos/not-a-uuid/finalize", headers=BEARER).status_code == 404
    assert client.delete("/videos/not-a-uuid", headers=BEARER).status_code == 404
    assert client.post("/videos/not-a-uuid/attempts", headers=BEARER).status_code == 404


def test_reservation_validation_rejects_bad_duration_content_type_and_size(monkeypatch):
    app = create_app(
        Settings(
            database_url="postgresql+psycopg://test:test@localhost/test_only",
            supabase_url="https://project.example.test",
        )
    )

    async def allow_rate_limit() -> None:
        return None

    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)
    app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    app.dependency_overrides[user_session] = lambda: None

    client = TestClient(app)
    # Over 2 minutes
    resp = client.post(
        "/videos/reservations",
        headers=BEARER,
        json={
            "set_id": str(SET_ID),
            "source": "upload",
            "content_type": "video/mp4",
            "duration_seconds": 120.5,
            "declared_bytes": 1000,
        },
    )
    assert resp.status_code == 422

    # Unsupported content type
    resp = client.post(
        "/videos/reservations",
        headers=BEARER,
        json={
            "set_id": str(SET_ID),
            "source": "upload",
            "content_type": "image/png",
            "duration_seconds": 30,
            "declared_bytes": 1000,
        },
    )
    assert resp.status_code == 422

    # Non-positive declared bytes
    resp = client.post(
        "/videos/reservations",
        headers=BEARER,
        json={
            "set_id": str(SET_ID),
            "source": "upload",
            "content_type": "video/mp4",
            "duration_seconds": 30,
            "declared_bytes": 0,
        },
    )
    assert resp.status_code == 422


def test_unconfigured_storage_fails_closed_on_finalize(monkeypatch):
    fake_video = Video(
        id=uuid4(),
        owner_id=UUID(USER_ID),
        set_id=SET_ID,
        exercise_slug="dip",
        quota_bucket="dip",
        source=VideoSource.upload,
        slot_type=VideoSlotType.regular,
        upload_status=VideoUploadStatus.reserved,
        object_key=f"users/{USER_ID}/videos/test",
        content_type="video/mp4",
        duration_seconds=Decimal("30.00"),
        declared_bytes=1024,
        reserved_bytes=1024,
        actual_bytes=None,
        reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    class _FakeResult:
        def __init__(self, row):
            self._row = row

        def scalar_one_or_none(self):
            return self._row

        def scalar_one(self):
            return self._row

    class _FakeSession:
        def execute(self, stmt):
            sql = str(stmt)
            if "user_storage_quotas" in sql:
                return _FakeResult(None)
            return _FakeResult(fake_video)

    app = create_app(
        Settings(
            database_url="postgresql+psycopg://test:test@localhost/test_only",
            supabase_url="https://project.example.test",
        )
    )

    async def allow_rate_limit() -> None:
        return None

    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)
    app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    app.dependency_overrides[user_session] = lambda: _FakeSession()

    client = TestClient(app)
    resp = client.post(f"/videos/{fake_video.id}/finalize", headers=BEARER)
    assert resp.status_code == 503


# --- PostgreSQL integration, RLS, quota, reconciliation & concurrency tests ---


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_video_rls_constraints_and_deadlift_support(monkeypatch):
    storage = FakeStorage()
    queue = FakeQueue()
    app, engine, sf = _setup_pg_test_env(monkeypatch, storage=storage, queue=queue)
    try:
        _seed_workouts(sf)
        client = TestClient(app)

        # Feature 8 enables deadlift video capture in the shared 'other' quota bucket.
        deadlift_resp = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(DEADLIFT_SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 30,
                "declared_bytes": 100_000,
            },
        )
        assert deadlift_resp.status_code == 201
        assert deadlift_resp.json()["video"]["quota_bucket"] == "other"
        # Release deadlift reservation so subsequent quota assertions stay focused.
        deadlift_vid_id = deadlift_resp.json()["video"]["id"]
        assert (
            client.post(
                f"/videos/{deadlift_vid_id}/release", headers=BEARER
            ).status_code
            == 200
        )

        # User A reserves dip video.
        r1 = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 45,
                "declared_bytes": 500_000,
            },
        )
        assert r1.status_code == 201
        vid1 = r1.json()["video"]["id"]
        obj_key1 = r1.json()["video"]["object_key"]
        assert obj_key1 == f"users/{USER_ID}/videos/{vid1}"
        assert r1.json()["upload_target"]["object_key"] == obj_key1

        # User B cannot see, finalize, slot-update, queue, delete, or reserve on User A's data.
        assert client.get("/videos", headers=OTHER_BEARER).json() == []
        assert client.get(f"/videos/{vid1}", headers=OTHER_BEARER).status_code == 404
        assert (
            client.post(f"/videos/{vid1}/finalize", headers=OTHER_BEARER).status_code
            == 404
        )
        assert (
            client.patch(
                f"/videos/{vid1}/slot", headers=OTHER_BEARER, json={"slot_type": "pr"}
            ).status_code
            == 404
        )
        assert (
            client.post(f"/videos/{vid1}/attempts", headers=OTHER_BEARER).status_code
            == 404
        )
        assert client.delete(f"/videos/{vid1}", headers=OTHER_BEARER).status_code == 404
        assert (
            client.post(
                "/videos/reservations",
                headers=OTHER_BEARER,
                json={
                    "set_id": str(SET_ID),
                    "source": "upload",
                    "content_type": "video/mp4",
                    "duration_seconds": 30,
                    "declared_bytes": 1000,
                },
            ).status_code
            == 404
        )

        # DB FK blocks cross-user video creation even bypassing API.
        with sf() as s:
            s.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": OTHER_USER_ID},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            s.add(
                Video(
                    id=uuid4(),
                    owner_id=UUID(OTHER_USER_ID),
                    set_id=SET_ID,
                    exercise_slug="dip",
                    quota_bucket="dip",
                    source=VideoSource.upload,
                    slot_type=VideoSlotType.regular,
                    upload_status=VideoUploadStatus.reserved,
                    object_key=f"users/{OTHER_USER_ID}/videos/evil",
                    content_type="video/mp4",
                    duration_seconds=Decimal("10.00"),
                    declared_bytes=100,
                    reserved_bytes=100,
                )
            )
            with pytest.raises(IntegrityError):
                s.flush()
            s.rollback()

        # DB CHECK constraint rejects duration > 120s and stored invariant violation.
        with sf() as s:
            s.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": USER_ID},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            v = s.execute(select(Video).where(Video.id == UUID(vid1))).scalar_one()
            v.duration_seconds = Decimal("121.00")
            with pytest.raises(IntegrityError):
                s.flush()
            s.rollback()

        # Bench press goes into shared 'other' quota bucket.
        rb = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(BENCH_SET_ID),
                "source": "live",
                "content_type": "video/webm",
                "duration_seconds": 60,
                "declared_bytes": 250_000,
            },
        )
        assert rb.status_code == 201
        assert rb.json()["video"]["quota_bucket"] == "other"
        quota = client.get("/videos/quota", headers=BEARER).json()
        assert quota["live_count"] == 1
        assert quota["upload_count"] == 1
        assert quota["total_reserved_bytes"] == 750_000
    finally:
        _cleanup_pg_user_data(engine)
        engine.dispose()


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_reservation_reconciliation_release_and_reclaim(monkeypatch):
    storage = FakeStorage()
    queue = FakeQueue()
    app, engine, sf = _setup_pg_test_env(monkeypatch, storage=storage, queue=queue)
    try:
        _seed_workouts(sf)
        client = TestClient(app)

        # 1. Finalize with smaller actual size frees delta.
        r1 = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 30,
                "declared_bytes": 1_000_000,
            },
        )
        v1 = r1.json()["video"]
        storage.objects[v1["object_key"]] = 600_000
        f1 = client.post(f"/videos/{v1['id']}/finalize", headers=BEARER)
        assert f1.status_code == 200
        assert f1.json()["upload_status"] == "stored"
        assert f1.json()["actual_bytes"] == 600_000
        assert f1.json()["reserved_bytes"] == 600_000

        q = client.get("/videos/quota", headers=BEARER).json()
        assert q["total_used_bytes"] == 600_000
        assert q["total_reserved_bytes"] == 0

        # 2. Finalize with missing object releases reservation and commits!
        r2 = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 30,
                "declared_bytes": 400_000,
            },
        )
        v2 = r2.json()["video"]
        f2 = client.post(f"/videos/{v2['id']}/finalize", headers=BEARER)
        assert f2.status_code == 409
        v2_after = client.get(f"/videos/{v2['id']}", headers=BEARER).json()
        assert v2_after["upload_status"] == "released"
        assert v2_after["reserved_bytes"] == 0

        # 3. Finalize oversized upload past 2 GB dip quota removes blob & releases!
        r3 = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 30,
                "declared_bytes": 1_000_000,
            },
        )
        v3 = r3.json()["video"]
        storage.objects[v3["object_key"]] = 2 * GB_BYTES  # total would be > 2 GB
        f3 = client.post(f"/videos/{v3['id']}/finalize", headers=BEARER)
        assert f3.status_code == 409
        assert v3["object_key"] in storage.deleted_keys
        assert (
            client.get(f"/videos/{v3['id']}", headers=BEARER).json()["upload_status"]
            == "released"
        )

        # 4. Explicit release clears reservation and deletes partial blob.
        r4 = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 30,
                "declared_bytes": 500_000,
            },
        )
        v4 = r4.json()["video"]
        storage.objects[v4["object_key"]] = 100_000
        rel = client.post(f"/videos/{v4['id']}/release", headers=BEARER)
        assert rel.status_code == 200
        assert rel.json()["upload_status"] == "released"
        assert rel.json()["reserved_bytes"] == 0
        assert v4["object_key"] not in storage.objects

        # 5. Abandoned expired reservation is reclaimed.
        r5 = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 30,
                "declared_bytes": 700_000,
            },
        )
        v5 = r5.json()["video"]
        with sf() as s, s.begin():
            s.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": USER_ID},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            row = s.execute(
                select(Video).where(Video.id == UUID(v5["id"]))
            ).scalar_one()
            row.reservation_expires_at = datetime.now(UTC) - timedelta(minutes=1)
        reclaim = client.post("/videos/reservations/reclaim", headers=BEARER)
        assert reclaim.status_code == 200
        assert reclaim.json()["reclaimed_count"] == 1
        assert reclaim.json()["reclaimed_bytes"] == 700_000
    finally:
        _cleanup_pg_user_data(engine)
        engine.dispose()


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_item_limits_slot_uniqueness_and_safe_replacement(monkeypatch):
    storage = FakeStorage()
    queue = FakeQueue()
    app, engine, sf = _setup_pg_test_env(monkeypatch, storage=storage, queue=queue)
    try:
        _seed_workouts(sf)
        client = TestClient(app)

        # Fill live limit of 10; 11th live video rejected with 409.
        for i in range(10):
            r = client.post(
                "/videos/reservations",
                headers=BEARER,
                json={
                    "set_id": str(SET_ID),
                    "source": "live",
                    "content_type": "video/mp4",
                    "duration_seconds": 15,
                    "declared_bytes": 1_000,
                },
            )
            assert r.status_code == 201, i
        r11_live = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "live",
                "content_type": "video/mp4",
                "duration_seconds": 15,
                "declared_bytes": 1_000,
            },
        )
        assert r11_live.status_code == 409

        # Fill upload limit of 10: oldest is PR slot, 2nd oldest is regular.
        created_uploads = []
        for i in range(10):
            slot = "pr" if i == 0 else ("previous_session" if i == 1 else "regular")
            size = 1_500_000_000 if i == 0 else 50_000_000
            r = client.post(
                "/videos/reservations",
                headers=BEARER,
                json={
                    "set_id": str(SET_ID),
                    "source": "upload",
                    "content_type": "video/mp4",
                    "duration_seconds": 20,
                    "declared_bytes": size,
                    "slot_type": slot,
                },
            )
            assert r.status_code == 201, i
            v = r.json()["video"]
            storage.objects[v["object_key"]] = size
            assert (
                client.post(f"/videos/{v['id']}/finalize", headers=BEARER).status_code
                == 200
            )
            created_uploads.append(v)

        pr_vid = created_uploads[0]
        prev_vid = created_uploads[1]
        oldest_regular = created_uploads[2]

        # Trying a replacement that CANNOT fit in dip 2 GB bucket retains oldest_regular!
        too_big = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 20,
                "declared_bytes": 500_000_000,
                "slot_type": "regular",
            },
        )
        assert too_big.status_code == 409
        assert (
            client.get(f"/videos/{oldest_regular['id']}", headers=BEARER).status_code
            == 200
        )

        # Replacement that FITS replaces oldest_regular (NOT pr or previous_session).
        fits = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 20,
                "declared_bytes": 40_000_000,
                "slot_type": "regular",
            },
        )
        assert fits.status_code == 201
        assert fits.json()["replaced_video_id"] == oldest_regular["id"]
        assert client.get(f"/videos/{pr_vid['id']}", headers=BEARER).status_code == 200
        assert (
            client.get(f"/videos/{prev_vid['id']}", headers=BEARER).status_code == 200
        )
        assert (
            client.get(f"/videos/{oldest_regular['id']}", headers=BEARER).status_code
            == 404
        )

        # Promoting a different video to 'pr' demotes the old PR to 'regular' (keeps both).
        new_pr_id = fits.json()["video"]["id"]
        promote = client.patch(
            f"/videos/{new_pr_id}/slot",
            headers=BEARER,
            json={"slot_type": "pr"},
        )
        assert promote.status_code == 200
        assert promote.json()["slot_type"] == "pr"
        old_pr = client.get(f"/videos/{pr_vid['id']}", headers=BEARER).json()
        assert old_pr["slot_type"] == "regular"
    finally:
        _cleanup_pg_user_data(engine)
        engine.dispose()


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_attempt_lifecycle_lease_recovery_timeout_retry_delete_and_manual(monkeypatch):
    storage = FakeStorage()
    queue = FakeQueue()
    app, engine, sf = _setup_pg_test_env(monkeypatch, storage=storage, queue=queue)
    try:
        _seed_workouts(sf)
        client = TestClient(app)

        # Reserve & finalize a dip video.
        r = client.post(
            "/videos/reservations",
            headers=BEARER,
            json={
                "set_id": str(SET_ID),
                "source": "upload",
                "content_type": "video/mp4",
                "duration_seconds": 30,
                "declared_bytes": 500_000,
            },
        )
        v = r.json()["video"]
        # Cannot queue analysis before finalized.
        assert (
            client.post(f"/videos/{v['id']}/attempts", headers=BEARER).status_code
            == 409
        )

        storage.objects[v["object_key"]] = 500_000
        assert (
            client.post(f"/videos/{v['id']}/finalize", headers=BEARER).status_code
            == 200
        )

        # Queue attempt #1; second active attempt is rejected with 409.
        a1 = client.post(f"/videos/{v['id']}/attempts", headers=BEARER)
        assert a1.status_code == 201
        a1_id = UUID(a1.json()["id"])
        assert a1.json()["status"] == "queued"
        assert a1.json()["attempt_number"] == 1
        assert (
            client.post(f"/videos/{v['id']}/attempts", headers=BEARER).status_code
            == 409
        )

        # Claim as worker-1; worker-2 cannot claim while lease is valid.
        t0 = datetime.now(UTC)
        with sf() as s, s.begin():
            s.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": USER_ID},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            claimed = claim_attempt(
                s,
                attempt_id=a1_id,
                owner_id=UUID(USER_ID),
                lease_owner="worker-1",
                lease_seconds=60,
                now=t0,
            )
            assert claimed is not None
            assert claimed.status == ProcessingStatus.processing
            assert (
                claim_attempt(
                    s,
                    attempt_id=a1_id,
                    owner_id=UUID(USER_ID),
                    lease_owner="worker-2",
                    lease_seconds=60,
                    now=t0 + timedelta(seconds=10),
                )
                is None
            )

        # After lease expiry, worker-2 recovers it; stale worker-1 is fenced out.
        with sf() as s, s.begin():
            s.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": USER_ID},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            recovered = claim_attempt(
                s,
                attempt_id=a1_id,
                owner_id=UUID(USER_ID),
                lease_owner="worker-2",
                lease_seconds=60,
                now=t0 + timedelta(seconds=61),
            )
            assert recovered is not None
            assert recovered.lease_owner == "worker-2"
            assert (
                heartbeat_attempt(
                    s,
                    attempt_id=a1_id,
                    owner_id=UUID(USER_ID),
                    lease_owner="worker-1",
                    now=t0 + timedelta(seconds=62),
                )
                is None
            )
            assert (
                complete_attempt(
                    s,
                    attempt_id=a1_id,
                    owner_id=UUID(USER_ID),
                    lease_owner="worker-1",
                    now=t0 + timedelta(seconds=62),
                )
                is None
            )
            assert (
                fail_attempt(
                    s,
                    attempt_id=a1_id,
                    owner_id=UUID(USER_ID),
                    lease_owner="worker-1",
                    reason="stale",
                    message="stale worker",
                    now=t0 + timedelta(seconds=62),
                )
                is None
            )

        # After 30-minute timeout, attempt fails and video is retained for retry.
        with sf() as s, s.begin():
            s.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": USER_ID},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            timed_out = timeout_expired_attempts(
                s,
                owner_id=UUID(USER_ID),
                video_id=UUID(v["id"]),
                now=t0 + timedelta(seconds=MAX_PROCESSING_SECONDS + 5),
            )
            assert timed_out == [a1_id]

        # Video is retained; user can retry (attempt #2)!
        assert client.get(f"/videos/{v['id']}", headers=BEARER).status_code == 200
        a2 = client.post(f"/videos/{v['id']}/attempts", headers=BEARER)
        assert a2.status_code == 201
        assert a2.json()["attempt_number"] == 2

        # Enqueue failure retains video and records failed attempt.
        queue.fail = True
        with sf() as s, s.begin():
            s.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": USER_ID},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            row_a2 = s.execute(
                select(VideoAnalysisAttempt).where(
                    VideoAnalysisAttempt.id == UUID(a2.json()["id"])
                )
            ).scalar_one()
            row_a2.status = ProcessingStatus.failed
            row_a2.failure_reason = "processing_error"
            row_a2.failure_message = "boom"
            row_a2.completed_at = datetime.now(UTC)

        a3 = client.post(f"/videos/{v['id']}/attempts", headers=BEARER)
        assert a3.status_code == 503
        attempts = client.get(f"/videos/{v['id']}/attempts", headers=BEARER).json()
        assert attempts[0]["attempt_number"] == 3
        assert attempts[0]["status"] == "failed"
        assert attempts[0]["failure_reason"] == "enqueue_error"
        queue.fail = False

        # Manual analysis fallback saves status=manual, validated_reps=None, keeps video.
        manual = client.post(
            f"/videos/{v['id']}/manual-analysis",
            headers=BEARER,
            json={
                "include_in_progress": False,
                "primary_angle_deg": 88.5,
                "secondary_angle_deg": 50.0,
                "hip_travel": 0.41,
                "feedback": "Entered manually after failed run",
            },
        )
        assert manual.status_code == 200
        assert manual.json()["status"] == "manual"
        assert manual.json()["validated_reps"] is None
        assert manual.json()["include_in_progress"] is False

        # Queue attempt #4, then delete video: workout, set, and SetAnalysis stay intact!
        a4 = client.post(f"/videos/{v['id']}/attempts", headers=BEARER)
        assert a4.status_code == 201
        del_resp = client.delete(f"/videos/{v['id']}", headers=BEARER)
        assert del_resp.status_code == 204
        assert v["object_key"] not in storage.objects

        with sf() as s:
            s.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": USER_ID},
            )
            s.execute(text("SET LOCAL ROLE video_rls_tester"))
            assert (
                s.execute(
                    select(WorkoutSet).where(WorkoutSet.id == SET_ID)
                ).scalar_one_or_none()
                is not None
            )
            saved_analysis = s.execute(
                select(SetAnalysis).where(SetAnalysis.set_id == SET_ID)
            ).scalar_one()
            assert saved_analysis.status == AnalysisStatus.manual
            a4_row = s.execute(
                select(VideoAnalysisAttempt).where(
                    VideoAnalysisAttempt.id == UUID(a4.json()["id"])
                )
            ).scalar_one()
            assert a4_row.status == ProcessingStatus.failed
            assert a4_row.failure_reason == "video_deleted"
    finally:
        _cleanup_pg_user_data(engine)
        engine.dispose()


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_concurrent_reservations_and_attempts_are_atomic(monkeypatch):
    storage = FakeStorage()
    queue = FakeQueue()
    app, engine, sf = _setup_pg_test_env(monkeypatch, storage=storage, queue=queue)
    try:
        _seed_workouts(sf)

        # 1. Two concurrent 1.2 GB dip reservations in a 2 GB bucket: exactly ONE wins.
        def reserve_big(_):
            with TestClient(app) as client:
                return client.post(
                    "/videos/reservations",
                    headers=BEARER,
                    json={
                        "set_id": str(SET_ID),
                        "source": "upload",
                        "content_type": "video/mp4",
                        "duration_seconds": 60,
                        "declared_bytes": 1_200_000_000,
                    },
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(reserve_big, range(2)))
        codes = sorted(r.status_code for r in responses)
        assert codes == [201, 409]
        winner = next(r for r in responses if r.status_code == 201).json()["video"]

        # Finalize winner so we can test concurrent attempt creation.
        storage.objects[winner["object_key"]] = 1_200_000_000
        with TestClient(app) as client:
            assert (
                client.post(
                    f"/videos/{winner['id']}/finalize", headers=BEARER
                ).status_code
                == 200
            )

        # 2. Two concurrent attempt queues on the same video: exactly ONE wins.
        def queue_once(_):
            with TestClient(app) as client:
                return client.post(f"/videos/{winner['id']}/attempts", headers=BEARER)

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempt_resps = list(pool.map(queue_once, range(2)))
        attempt_codes = sorted(r.status_code for r in attempt_resps)
        assert attempt_codes == [201, 409]
    finally:
        _cleanup_pg_user_data(engine)
        engine.dispose()
