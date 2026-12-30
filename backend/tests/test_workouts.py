"""Workout API ownership, validation, and set logging tests."""

import os
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1/test_only"
)
os.environ.setdefault("SUPABASE_URL", "https://project.example.test")

from app import db, security
from app.config import Settings
from app.main import create_app
from app.models.exercise import Exercise, LoadModel
from app.models.template import WorkoutTemplate
from app.models.workout import WorkoutSession, WorkoutSet
from app.workouts import user_session

USER_ID = "0f2a6a17-a5cf-4e84-a635-33b201c01d4a"
OTHER_USER_ID = "82e1b08f-4be8-4c8f-9e82-9e4ac86b702f"
BEARER = {"Authorization": "Bearer valid"}
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
WORKOUT_ID = UUID("1aa2a6b5-0243-4536-b929-d10c2254d064")
EXERCISE_ID = UUID("5f000003-0000-4000-8000-000000000003")


class FakeResult:
    def __init__(self, rows=(), scalar=None):
        self.rows = list(rows)
        self.scalar = scalar

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None

    def scalar_one(self):
        if self.scalar is not None:
            return self.scalar
        return self.rows[0]


class FakeSession:
    def __init__(self, results=()):
        self.results = list(results)
        self.added = []

    def execute(self, _statement):
        return self.results.pop(0)

    def add(self, row):
        self.added.append(row)

    def flush(self):
        return None


def make_app(monkeypatch, *results):
    app = create_app(
        Settings(
            database_url="postgresql+psycopg://test:test@localhost/test_only",
            supabase_url="https://project.example.test",
        )
    )

    async def allow_rate_limit():
        return None

    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)
    app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    database_session = FakeSession(results)
    app.dependency_overrides[user_session] = lambda: database_session
    return app, database_session


def make_workout(owner_id=USER_ID, *, finished_at=None):
    return WorkoutSession(
        id=WORKOUT_ID,
        owner_id=UUID(owner_id),
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        finished_at=finished_at,
        sets=[],
    )


def make_exercise(owner_id=None):
    return Exercise(
        id=EXERCISE_ID,
        name="Dip",
        slug="dip",
        load_model=LoadModel.calisthenics,
        owner_id=UUID(owner_id) if owner_id else None,
    )


def test_create_workout_requires_authentication():
    app = create_app(
        Settings(
            database_url="postgresql+psycopg://test:test@localhost/test_only",
            supabase_url="https://project.example.test",
        )
    )

    async def allow_rate_limit():
        return None

    app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit

    response = TestClient(app).post("/workouts", json={})

    assert response.status_code == 401


def test_create_workout_creates_an_owned_session(monkeypatch):
    app, fake = make_app(monkeypatch)

    response = TestClient(app).post("/workouts", headers=BEARER, json={})

    assert response.status_code == 201
    assert UUID(response.json()["id"]) == fake.added[0].id
    assert fake.added[0].owner_id == UUID(USER_ID)
    assert response.json()["template_id"] is None


def test_create_workout_returns_404_for_unknown_template(monkeypatch):
    app, _fake = make_app(monkeypatch, FakeResult([]))

    response = TestClient(app).post(
        "/workouts",
        headers=BEARER,
        json={"template_id": "6f000001-0000-4000-8000-000000000001"},
    )

    assert response.status_code == 404


def test_create_workout_allows_owned_active_custom_template(monkeypatch):
    template_id = UUID("6f000001-0000-4000-8000-000000000099")
    owned_template = WorkoutTemplate(
        id=template_id,
        name="My Block",
        owner_id=UUID(USER_ID),
    )
    app, fake = make_app(monkeypatch, FakeResult([owned_template]))

    response = TestClient(app).post(
        "/workouts",
        headers=BEARER,
        json={"template_id": str(template_id)},
    )

    assert response.status_code == 201
    assert response.json()["template_id"] == str(template_id)
    assert fake.added[0].template_id == template_id


def test_workout_history_returns_only_rows_visible_in_rls_scope(monkeypatch):
    app, _fake = make_app(monkeypatch, FakeResult([make_workout()]))

    response = TestClient(app).get("/workouts", headers=BEARER)

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [str(WORKOUT_ID)]
    assert response.json()[0]["sets"] == []


def test_workout_history_returns_empty_when_rls_hides_other_users_rows(monkeypatch):
    app, _fake = make_app(monkeypatch, FakeResult([]))

    response = TestClient(app).get("/workouts", headers=BEARER)

    assert response.status_code == 200
    assert response.json() == []


def test_get_workout_hides_another_users_session(monkeypatch):
    app, _fake = make_app(monkeypatch, FakeResult([]))

    response = TestClient(app).get(f"/workouts/{WORKOUT_ID}", headers=BEARER)

    assert response.status_code == 404


def test_get_workout_returns_the_callers_sets(monkeypatch):
    workout = make_workout()
    app, _fake = make_app(monkeypatch, FakeResult([workout]))

    response = TestClient(app).get(f"/workouts/{WORKOUT_ID}", headers=BEARER)

    assert response.status_code == 200
    assert response.json()["id"] == str(WORKOUT_ID)
    assert response.json()["sets"] == []


def test_log_set_stores_exercise_reps_weight_and_rpe(monkeypatch):
    app, fake = make_app(
        monkeypatch,
        FakeResult([make_workout()]),
        FakeResult([make_exercise()]),
        FakeResult(scalar=1),
    )

    response = TestClient(app).post(
        f"/workouts/{WORKOUT_ID}/sets",
        headers=BEARER,
        json={"exercise_id": str(EXERCISE_ID), "reps": 8, "weight": 20, "rpe": 8.5},
    )

    assert response.status_code == 201
    assert response.json()["exercise_name"] == "Dip"
    assert response.json()["position"] == 1
    assert response.json()["reps"] == 8
    assert Decimal(response.json()["weight"]) == Decimal("20.00")
    assert Decimal(response.json()["rpe"]) == Decimal("8.5")
    assert fake.added[0].owner_id == UUID(USER_ID)


def test_log_set_returns_404_for_another_users_workout(monkeypatch):
    app, _fake = make_app(monkeypatch, FakeResult([]))

    response = TestClient(app).post(
        f"/workouts/{WORKOUT_ID}/sets",
        headers=BEARER,
        json={"exercise_id": str(EXERCISE_ID), "reps": 8, "weight": 20, "rpe": 8},
    )

    assert response.status_code == 404


def test_log_set_rejects_invalid_reps_and_rpe(monkeypatch):
    app, _fake = make_app(monkeypatch)

    response = TestClient(app).post(
        f"/workouts/{WORKOUT_ID}/sets",
        headers=BEARER,
        json={"exercise_id": str(EXERCISE_ID), "reps": 0, "weight": 20, "rpe": 11},
    )

    assert response.status_code == 422


def test_finish_workout_sets_completion_time(monkeypatch):
    app, _fake = make_app(monkeypatch, FakeResult([make_workout()]))

    response = TestClient(app).post(f"/workouts/{WORKOUT_ID}/finish", headers=BEARER)

    assert response.status_code == 200
    assert response.json()["finished_at"] is not None


def test_finish_workout_returns_404_for_another_users_session(monkeypatch):
    app, _fake = make_app(monkeypatch, FakeResult([]))

    response = TestClient(app).post(f"/workouts/{WORKOUT_ID}/finish", headers=BEARER)

    assert response.status_code == 404


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_workout_rls_and_composite_fk_isolate_sessions_and_sets(monkeypatch):
    from alembic.config import Config

    import app.config as app_config
    from alembic import command

    monkeypatch.setattr(app_config.settings, "database_url", TEST_DATABASE_URL)
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(TEST_DATABASE_URL, pool_size=3, max_overflow=0)
    monkeypatch.setattr(
        db,
        "SessionLocal",
        sessionmaker(bind=engine, autoflush=False, autocommit=False),
    )

    setup = engine.connect()
    setup.execute(
        text(
            "DO $$ BEGIN "
            "CREATE ROLE workout_session_rls_tester; "
            "EXCEPTION WHEN duplicate_object THEN NULL; "
            "END $$"
        )
    )
    setup.execute(
        text(
            "GRANT SELECT, INSERT, UPDATE ON workout_sessions "
            "TO workout_session_rls_tester"
        )
    )
    setup.execute(
        text("GRANT SELECT, INSERT ON workout_sets TO workout_session_rls_tester")
    )
    setup.execute(text("GRANT SELECT ON exercises TO workout_session_rls_tester"))
    setup.commit()
    setup.close()

    workout = WorkoutSession(id=WORKOUT_ID, owner_id=UUID(USER_ID))
    logged_set = WorkoutSet(
        id=UUID("0672daab-a59a-409a-a114-79572ca48994"),
        workout_id=WORKOUT_ID,
        owner_id=UUID(USER_ID),
        exercise_id=EXERCISE_ID,
        position=1,
        reps=8,
        weight=Decimal("20.00"),
        rpe=Decimal("8.0"),
        exercise_name="Dip",
    )

    try:
        user_a = db.get_user_session(USER_ID)
        session_a = next(user_a)
        session_a.execute(text("SET LOCAL ROLE workout_session_rls_tester"))
        session_a.add_all([workout, logged_set])
        with pytest.raises(StopIteration):
            next(user_a)

        user_b = db.get_user_session(OTHER_USER_ID)
        session_b = next(user_b)
        session_b.execute(text("SET LOCAL ROLE workout_session_rls_tester"))
        assert session_b.execute(select(WorkoutSession)).scalars().all() == []
        assert session_b.execute(select(WorkoutSet)).scalars().all() == []
        session_b.add(
            WorkoutSet(
                id=UUID("16d5c892-6785-4eb1-8ae1-2a6bed07717f"),
                workout_id=WORKOUT_ID,
                owner_id=UUID(OTHER_USER_ID),
                exercise_id=EXERCISE_ID,
                position=1,
                reps=1,
                weight=Decimal(0),
                rpe=Decimal(1),
                exercise_name="Dip",
            )
        )
        with pytest.raises(IntegrityError):
            session_b.flush()
        user_b.close()
    finally:
        cleanup = engine.connect()
        cleanup.execute(
            text("SELECT set_config('app.user_id', :owner_id, false)"),
            {"owner_id": USER_ID},
        )
        cleanup.execute(
            text("DELETE FROM workout_sessions WHERE owner_id = :owner_id"),
            {"owner_id": USER_ID},
        )
        cleanup.execute(
            text(
                "DO $$ BEGIN DROP ROLE workout_session_rls_tester; "
                "EXCEPTION WHEN OTHERS THEN NULL; END $$"
            )
        )
        cleanup.commit()
        cleanup.close()
        engine.dispose()
