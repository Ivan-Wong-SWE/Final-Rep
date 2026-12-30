import os
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID, uuid4

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1/test_only"
)
os.environ.setdefault("SUPABASE_URL", "https://project.example.test")

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app import db, security
from app.catalog import user_session
from app.config import Settings
from app.main import create_app
from app.models.exercise import Exercise, LoadModel
from app.models.template import WorkoutTemplate, WorkoutTemplateExercise

USER_ID = "0f2a6a17-a5cf-4e84-a635-33b201c01d4a"
OTHER_USER_ID = "82e1b08f-4be8-4c8f-9e82-9e4ac86b702f"
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
BEARER = {"Authorization": "Bearer valid"}


def make_app():
    app_settings = Settings(
        database_url="postgresql+psycopg://test:test@localhost/test_only",
        supabase_url="https://project.example.test",
    )
    test_app = create_app(app_settings)

    async def allow_rate_limit() -> None:
        return None

    test_app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    return test_app


def make_catalog_app(monkeypatch):
    test_app = make_app()
    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)
    return test_app


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self.rows)

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None


class FakeSession:
    """Stands in for the RLS-scoped session, replaying queued query results."""

    def __init__(self, results):
        self.results = list(results)
        self.added = []

    def execute(self, statement, params=None):
        return self.results.pop(0)

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        return None


def with_fake_session(test_app, *results):
    fake = FakeSession(results)
    test_app.dependency_overrides[user_session] = lambda: fake
    return fake


def make_exercise(
    name="Dip",
    slug="dip",
    user_id=None,
    exercise_id=None,
    load_model=LoadModel.calisthenics,
):
    return Exercise(
        id=exercise_id or uuid4(),
        name=name,
        slug=slug,
        load_model=load_model,
        owner_id=UUID(user_id) if user_id else None,
    )


def test_exercises_list_requires_a_bearer_token():
    response = TestClient(make_app()).get("/exercises")

    assert response.status_code == 401
    assert response.json()["detail"] == "Bearer token required"


def test_exercises_list_rejects_an_invalid_bearer_token(monkeypatch):
    test_app = make_app()
    monkeypatch.setattr(
        security, "verified_user_id", Mock(side_effect=jwt.InvalidTokenError())
    )

    response = TestClient(test_app).get(
        "/exercises", headers={"Authorization": "Bearer bad"}
    )

    assert response.status_code == 401


def test_exercises_list_returns_seeded_and_own_custom_exercises(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    system = make_exercise(name="Squat", slug="squat")
    custom = make_exercise(name="Ring Pulls", slug="ring-pulls", user_id=USER_ID)
    with_fake_session(test_app, FakeResult([system, custom]))

    response = TestClient(test_app).get("/exercises", headers=BEARER)

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    assert {item["is_system"] for item in payload} == {True, False}
    assert all(item["load_model"] in ("calisthenics", "weights") for item in payload)


def test_exercises_list_never_shows_another_users_custom_exercise(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    system = make_exercise(name="Squat", slug="squat")
    # RLS filters other users' rows at the database level, so the session
    # under USER_ID only ever yields system rows plus this user's own rows.
    with_fake_session(test_app, FakeResult([system]))

    response = TestClient(test_app).get("/exercises", headers=BEARER)

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == ["Squat"]


def test_create_custom_exercise_for_calisthenics(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    fake = with_fake_session(test_app, FakeResult([]))

    response = TestClient(test_app).post(
        "/exercises",
        headers=BEARER,
        json={"name": "Ring Pulls", "load_model": "calisthenics"},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["name"] == "Ring Pulls"
    assert payload["slug"] == "ring-pulls"
    assert payload["load_model"] == "calisthenics"
    assert payload["is_system"] is False
    assert fake.added[0].owner_id == UUID(USER_ID)


def test_create_custom_exercise_for_weights(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    fake = with_fake_session(test_app, FakeResult([]))

    response = TestClient(test_app).post(
        "/exercises",
        headers=BEARER,
        json={"name": "Farmer Carry", "load_model": "weights"},
    )

    assert response.status_code == 201
    assert fake.added[0].load_model == LoadModel.weights


def test_create_custom_exercise_rejects_invalid_load_model(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    with_fake_session(test_app, FakeResult([]))

    response = TestClient(test_app).post(
        "/exercises",
        headers=BEARER,
        json={"name": "Pool Ladder", "load_model": "swimming"},
    )

    assert response.status_code == 422


def test_create_custom_exercise_rejects_blank_and_overlong_names(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    with_fake_session(test_app, FakeResult([]))

    client = TestClient(test_app)
    blank = client.post(
        "/exercises", headers=BEARER, json={"name": "   ", "load_model": "weights"}
    )
    overlong = client.post(
        "/exercises",
        headers=BEARER,
        json={"name": "x" * 121, "load_model": "weights"},
    )

    assert [blank.status_code, overlong.status_code] == [422, 422]


def test_create_custom_exercise_rejects_a_duplicate_name(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    # The seeded "Dip" reserves the slug for every user.
    with_fake_session(test_app, FakeResult([make_exercise(name="Dip", slug="dip")]))

    response = TestClient(test_app).post(
        "/exercises",
        headers=BEARER,
        json={"name": "Dip!!!", "load_model": "calisthenics"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Exercise name already exists"


def test_create_custom_exercise_requires_a_bearer_token():
    response = TestClient(make_app()).post(
        "/exercises", json={"name": "Ring Pulls", "load_model": "calisthenics"}
    )

    assert response.status_code == 401


def test_update_exercise_rejects_another_users_exercise(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    theirs = make_exercise(name="Their Move", slug="their-move", user_id=OTHER_USER_ID)
    with_fake_session(test_app, FakeResult([theirs]))

    response = TestClient(test_app).patch(
        f"/exercises/{theirs.id}", headers=BEARER, json={"name": "Mine"}
    )

    assert response.status_code == 404
    assert "their-move" not in response.text
    assert "Their Move" not in response.text


def test_archived_exercise_cannot_be_updated(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    archived = make_exercise(name="Old Move", slug="old-move", user_id=USER_ID)
    archived.archived_at = datetime.now(UTC)
    with_fake_session(test_app, FakeResult([archived]))

    response = TestClient(test_app).patch(
        f"/exercises/{archived.id}", headers=BEARER, json={"name": "New Name"}
    )

    assert response.status_code == 404


def test_update_exercise_rejects_a_system_exercise(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    system = make_exercise(name="Squat", slug="squat")
    with_fake_session(test_app, FakeResult([system]))

    response = TestClient(test_app).patch(
        f"/exercises/{system.id}", headers=BEARER, json={"name": "Deep Squat"}
    )

    assert response.status_code == 404


def test_update_exercise_rejects_malformed_ids(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    with_fake_session(test_app)

    response = TestClient(test_app).patch(
        "/exercises/not-a-uuid", headers=BEARER, json={"name": "Anything"}
    )

    assert response.status_code == 404


def test_update_exercise_requires_at_least_one_field(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    own = make_exercise(name="Own Move", slug="own-move", user_id=USER_ID)
    with_fake_session(test_app, FakeResult([own]))

    response = TestClient(test_app).patch(
        f"/exercises/{own.id}", headers=BEARER, json={}
    )

    assert response.status_code == 422


def test_update_exercise_renames_own_exercise(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    own = make_exercise(name="Own Move", slug="own-move", user_id=USER_ID)
    with_fake_session(test_app, FakeResult([own]), FakeResult([]))

    response = TestClient(test_app).patch(
        f"/exercises/{own.id}",
        headers=BEARER,
        json={"name": "Renamed Move", "load_model": "weights"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "Renamed Move"
    assert payload["slug"] == "renamed-move"
    assert payload["load_model"] == "weights"


def test_update_exercise_rejects_renaming_onto_an_existing_name(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    own = make_exercise(name="Own Move", slug="own-move", user_id=USER_ID)
    system = make_exercise(name="Dip", slug="dip")
    with_fake_session(test_app, FakeResult([own]), FakeResult([system]))

    response = TestClient(test_app).patch(
        f"/exercises/{own.id}", headers=BEARER, json={"name": "Dip"}
    )

    assert response.status_code == 409


def test_delete_exercise_archives_own_custom_exercise(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    own = make_exercise(name="Own Move", slug="own-move", user_id=USER_ID)
    with_fake_session(test_app, FakeResult([own]))

    response = TestClient(test_app).delete(f"/exercises/{own.id}", headers=BEARER)

    assert response.status_code == 204
    assert own.archived_at is not None


def test_delete_exercise_rejects_another_users_exercise(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    theirs = make_exercise(name="Their Move", slug="their-move", user_id=OTHER_USER_ID)
    with_fake_session(test_app, FakeResult([theirs]))

    response = TestClient(test_app).delete(f"/exercises/{theirs.id}", headers=BEARER)

    assert response.status_code == 404
    assert "Their Move" not in response.text


def test_delete_exercise_rejects_a_system_exercise(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    system = make_exercise(name="Dip", slug="dip")
    with_fake_session(test_app, FakeResult([system]))

    response = TestClient(test_app).delete(f"/exercises/{system.id}", headers=BEARER)

    assert response.status_code == 404


def test_delete_exercise_requires_a_bearer_token():
    response = TestClient(make_app()).delete("/exercises/anything")

    assert response.status_code == 401


def make_template():
    template = WorkoutTemplate(
        id=UUID("6f000001-0000-4000-8000-000000000001"),
        name="MPDS",
        description="Muscle up, dip, pull-up, and squat.",
    )
    exercise = make_exercise(name="Dip", slug="dip")
    entry = WorkoutTemplateExercise(
        template_id=template.id,
        exercise_id=exercise.id,
        position=1,
        default_sets=3,
        default_target_reps=1,
        default_target_rpes=[8, 9, 10],
    )
    return template, exercise, entry


def test_templates_list_requires_a_bearer_token():
    response = TestClient(make_app()).get("/templates")

    assert response.status_code == 401


def test_templates_list_returns_read_only_templates_in_order(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    template, exercise, entry = make_template()
    with_fake_session(
        test_app,
        FakeResult([template]),
        FakeResult([(entry, exercise)]),
    )

    response = TestClient(test_app).get("/templates", headers=BEARER)

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["name"] == "MPDS"
    assert [item["name"] for item in payload[0]["exercises"]] == ["Dip"]
    assert payload[0]["exercises"][0]["position"] == 1
    assert payload[0]["exercises"][0]["default_sets"] == 3
    assert payload[0]["exercises"][0]["default_target_reps"] == 1
    assert payload[0]["exercises"][0]["default_target_rpes"] == [8, 9, 10]


def test_template_by_id_returns_ordered_exercises(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    template, exercise, entry = make_template()
    with_fake_session(
        test_app,
        FakeResult([template]),
        FakeResult([(entry, exercise)]),
    )

    response = TestClient(test_app).get(
        f"/templates/{template.id}",
        headers=BEARER,
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == str(template.id)
    assert payload["exercises"][0]["name"] == "Dip"


def test_template_by_id_returns_404_for_unknown_and_malformed_ids(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    with_fake_session(
        test_app,
        FakeResult([]),
        FakeResult([]),
        FakeResult([]),
        FakeResult([]),
    )
    client = TestClient(test_app)

    unknown = client.get(
        "/templates/6f000009-0000-4000-8000-000000000009", headers=BEARER
    )
    malformed = client.get("/templates/not-a-uuid", headers=BEARER)

    assert [unknown.status_code, malformed.status_code] == [404, 404]


def test_custom_template_endpoints_require_authentication():
    client = TestClient(make_app())
    template_id = "6f000001-0000-4000-8000-000000000001"
    assert (
        client.post(
            "/templates",
            json={
                "name": "Push Day",
                "exercises": [{"exercise_id": str(uuid4())}],
            },
        ).status_code
        == 401
    )
    assert client.post(f"/templates/{template_id}/copy", json={}).status_code == 401
    assert (
        client.patch(f"/templates/{template_id}", json={"name": "Renamed"}).status_code
        == 401
    )
    assert client.delete(f"/templates/{template_id}").status_code == 401


def test_create_custom_template_persists_owner_and_ordered_exercises(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    dip = make_exercise(name="Dip", slug="dip")
    squat = make_exercise(name="Squat", slug="squat")
    fake = with_fake_session(test_app, FakeResult([dip, squat]))

    response = TestClient(test_app).post(
        "/templates",
        headers=BEARER,
        json={
            "name": "  Lower/Upper  ",
            "description": "  Custom block  ",
            "exercises": [
                {
                    "exercise_id": str(dip.id),
                    "default_sets": 4,
                    "default_target_reps": 5,
                    "default_target_rpes": [7, 8, 8, 9],
                    "default_rest_seconds": 120,
                },
                {"exercise_id": str(squat.id), "default_sets": 3},
            ],
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["name"] == "Lower/Upper"
    assert payload["description"] == "Custom block"
    assert payload["is_custom"] is True
    assert payload["source_template_id"] is None
    assert [e["position"] for e in payload["exercises"]] == [1, 2]
    assert [e["name"] for e in payload["exercises"]] == ["Dip", "Squat"]
    assert payload["exercises"][0]["default_rest_seconds"] == 120
    assert fake.added[0].owner_id == UUID(USER_ID)


def test_create_custom_template_rejects_bad_input_and_missing_exercise(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    with_fake_session(test_app, FakeResult([]))
    client = TestClient(test_app)

    empty_exercises = client.post(
        "/templates",
        headers=BEARER,
        json={"name": "Bad", "exercises": []},
    )
    assert empty_exercises.status_code == 422

    bad_rpe = client.post(
        "/templates",
        headers=BEARER,
        json={
            "name": "Bad RPE",
            "exercises": [
                {"exercise_id": str(uuid4()), "default_target_rpes": [11]},
            ],
        },
    )
    assert bad_rpe.status_code == 422

    missing_exercise = client.post(
        "/templates",
        headers=BEARER,
        json={
            "name": "Hidden Exercise",
            "exercises": [{"exercise_id": str(uuid4())}],
        },
    )
    assert missing_exercise.status_code == 404


def test_copy_template_creates_owned_copy_with_source_id(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    template, exercise, entry = make_template()
    fake = with_fake_session(
        test_app,
        FakeResult([template]),
        FakeResult([(entry, exercise)]),
    )

    response = TestClient(test_app).post(
        f"/templates/{template.id}/copy",
        headers=BEARER,
        json={"name": "My MPDS"},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["name"] == "My MPDS"
    assert payload["description"] == template.description
    assert payload["is_custom"] is True
    assert payload["source_template_id"] == str(template.id)
    assert payload["id"] != str(template.id)
    assert payload["exercises"][0]["name"] == "Dip"
    assert fake.added[0].owner_id == UUID(USER_ID)


def test_update_template_updates_fields_and_replaces_exercises(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    squat = make_exercise(name="Squat", slug="squat")
    custom = WorkoutTemplate(
        id=uuid4(),
        name="Old Name",
        description="Old desc",
        owner_id=UUID(USER_ID),
    )
    with_fake_session(
        test_app,
        FakeResult([custom]),
        FakeResult([squat]),
        FakeResult([]),
    )

    response = TestClient(test_app).patch(
        f"/templates/{custom.id}",
        headers=BEARER,
        json={
            "name": "New Name",
            "description": None,
            "exercises": [{"exercise_id": str(squat.id), "default_sets": 5}],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "New Name"
    assert payload["description"] is None
    assert [e["name"] for e in payload["exercises"]] == ["Squat"]
    assert payload["exercises"][0]["default_sets"] == 5

    # Reject empty/null updates.
    client = TestClient(test_app)
    assert (
        client.patch(f"/templates/{custom.id}", headers=BEARER, json={}).status_code
        == 422
    )
    assert (
        client.patch(
            f"/templates/{custom.id}", headers=BEARER, json={"name": None}
        ).status_code
        == 422
    )


def test_update_and_delete_template_reject_system_and_other_user(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    system, _exercise, _entry = make_template()
    other = WorkoutTemplate(
        id=uuid4(),
        name="Other",
        owner_id=UUID(OTHER_USER_ID),
    )
    with_fake_session(
        test_app,
        FakeResult([system]),
        FakeResult([system]),
        FakeResult([other]),
        FakeResult([other]),
    )
    client = TestClient(test_app)

    assert (
        client.patch(
            f"/templates/{system.id}", headers=BEARER, json={"name": "Hack"}
        ).status_code
        == 404
    )
    assert client.delete(f"/templates/{system.id}", headers=BEARER).status_code == 404
    assert (
        client.patch(
            f"/templates/{other.id}", headers=BEARER, json={"name": "Steal"}
        ).status_code
        == 404
    )
    assert client.delete(f"/templates/{other.id}", headers=BEARER).status_code == 404


def test_delete_template_archives_owned_custom_template(monkeypatch):
    test_app = make_catalog_app(monkeypatch)
    custom = WorkoutTemplate(
        id=uuid4(),
        name="Mine",
        owner_id=UUID(USER_ID),
    )
    with_fake_session(test_app, FakeResult([custom]))

    response = TestClient(test_app).delete(f"/templates/{custom.id}", headers=BEARER)

    assert response.status_code == 204
    assert custom.archived_at is not None


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_rls_isolates_custom_templates_and_keeps_system_immutable(monkeypatch):
    from alembic.config import Config
    from sqlalchemy.exc import IntegrityError, ProgrammingError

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
            "CREATE ROLE custom_template_rls_tester; "
            "EXCEPTION WHEN duplicate_object THEN NULL; "
            "END $$"
        )
    )
    setup.execute(
        text(
            "GRANT SELECT ON exercises TO custom_template_rls_tester; "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON "
            "workout_templates, workout_template_exercises "
            "TO custom_template_rls_tester"
        )
    )
    setup.commit()
    setup.close()

    dip_id = UUID("5f000003-0000-4000-8000-000000000003")
    mpds_id = UUID("6f000001-0000-4000-8000-000000000001")
    custom_id = uuid4()

    try:
        # User A creates a custom template and one entry.
        user_a = db.get_user_session(USER_ID)
        session_a = next(user_a)
        session_a.execute(text("SET LOCAL ROLE custom_template_rls_tester"))
        session_a.add(
            WorkoutTemplate(
                id=custom_id,
                name="User A Program",
                owner_id=UUID(USER_ID),
                source_template_id=mpds_id,
            )
        )
        session_a.flush()
        session_a.add(
            WorkoutTemplateExercise(
                template_id=custom_id,
                exercise_id=dip_id,
                position=1,
                default_sets=3,
                default_target_reps=8,
                default_rest_seconds=90,
            )
        )
        with pytest.raises(StopIteration):
            next(user_a)

        # User B sees MPDS but not User A's custom template or its entries.
        user_b = db.get_user_session(OTHER_USER_ID)
        session_b = next(user_b)
        session_b.execute(text("SET LOCAL ROLE custom_template_rls_tester"))
        visible_ids = {
            row.id for row in session_b.execute(select(WorkoutTemplate)).scalars().all()
        }
        assert mpds_id in visible_ids
        assert custom_id not in visible_ids
        b_entries = (
            session_b.execute(
                select(WorkoutTemplateExercise).where(
                    WorkoutTemplateExercise.template_id == custom_id
                )
            )
            .scalars()
            .all()
        )
        assert b_entries == []

        # User B cannot insert an entry into User A's template or the system template.
        session_b.add(
            WorkoutTemplateExercise(
                template_id=custom_id,
                exercise_id=dip_id,
                position=2,
            )
        )
        with pytest.raises(ProgrammingError):
            session_b.flush()
        user_b.close()

        # System template cannot be updated by a user.
        user_a_sys = db.get_user_session(USER_ID)
        session_sys = next(user_a_sys)
        session_sys.execute(text("SET LOCAL ROLE custom_template_rls_tester"))
        updated = session_sys.execute(
            text("UPDATE workout_templates SET name = 'Tampered' WHERE id = :tid"),
            {"tid": mpds_id},
        )
        assert updated.rowcount == 0
        user_a_sys.close()

        # CHECK constraint rejects non-positive default_sets.
        user_a_chk = db.get_user_session(USER_ID)
        session_chk = next(user_a_chk)
        session_chk.execute(text("SET LOCAL ROLE custom_template_rls_tester"))
        session_chk.add(
            WorkoutTemplateExercise(
                template_id=custom_id,
                exercise_id=dip_id,
                position=2,
                default_sets=0,
            )
        )
        with pytest.raises(IntegrityError):
            session_chk.flush()
        user_a_chk.close()
    finally:
        cleanup = engine.connect()
        cleanup.execute(
            text("DELETE FROM workout_templates WHERE owner_id = :owner_id"),
            {"owner_id": USER_ID},
        )
        cleanup.execute(
            text(
                "DO $$ BEGIN DROP ROLE custom_template_rls_tester; "
                "EXCEPTION WHEN OTHERS THEN NULL; END $$"
            )
        )
        cleanup.commit()
        cleanup.close()
        engine.dispose()


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_rls_isolates_custom_exercises_between_two_users(monkeypatch):
    from alembic.config import Config

    import app.config as app_config
    from alembic import command

    # Apply the catalog migration (idempotent) to the disposable test database.
    monkeypatch.setattr(app_config.settings, "database_url", TEST_DATABASE_URL)
    command.upgrade(Config("alembic.ini"), "head")

    # The test holds sessions across user A/B checks and opens a cleanup
    # connection in finally, so reserve enough connections to avoid deadlock.
    engine = create_engine(TEST_DATABASE_URL, pool_size=3, max_overflow=0)
    monkeypatch.setattr(
        db,
        "SessionLocal",
        sessionmaker(bind=engine, autoflush=False, autocommit=False),
    )

    # The connecting role is the table owner/superuser in CI, so run as a
    # plain role to make RLS actually enforce policies.
    setup = engine.connect()
    setup.execute(
        text(
            "DO $$ BEGIN "
            "CREATE ROLE exercise_catalog_rls_tester; "
            "EXCEPTION WHEN duplicate_object THEN NULL; "
            "END $$"
        )
    )
    setup.execute(
        text(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON exercises "
            "TO exercise_catalog_rls_tester"
        )
    )
    setup.commit()
    setup.close()

    private = Exercise(
        id=uuid4(),
        name="Private Move",
        slug=f"private-{uuid4()}",
        load_model=LoadModel.calisthenics,
        owner_id=UUID(USER_ID),
    )
    private_id = private.id

    try:
        user_a = db.get_user_session(USER_ID)
        session_a = next(user_a)
        session_a.execute(text("SET LOCAL ROLE exercise_catalog_rls_tester"))
        session_a.add(private)
        with pytest.raises(StopIteration):
            next(user_a)

        user_b = db.get_user_session(OTHER_USER_ID)
        session_b = next(user_b)
        session_b.execute(text("SET LOCAL ROLE exercise_catalog_rls_tester"))
        visible = (
            session_b.execute(select(Exercise).where(Exercise.id == private_id))
            .scalars()
            .all()
        )
        assert visible == []
        own_count = session_b.execute(
            text("SELECT count(*) FROM exercises WHERE owner_id = :owner_id"),
            {"owner_id": OTHER_USER_ID},
        ).scalar_one()
        assert own_count == 0
        user_b.close()

        user_a2 = db.get_user_session(USER_ID)
        session_a2 = next(user_a2)
        session_a2.execute(text("SET LOCAL ROLE exercise_catalog_rls_tester"))
        own_rows = (
            session_a2.execute(select(Exercise).where(Exercise.id == private_id))
            .scalars()
            .all()
        )
        assert len(own_rows) == 1
        with pytest.raises(StopIteration):
            next(user_a2)
    finally:
        cleanup = engine.connect()
        cleanup.execute(
            text("DELETE FROM exercises WHERE owner_id = :owner_id"),
            {"owner_id": USER_ID},
        )
        cleanup.execute(
            text(
                "DO $$ BEGIN "
                "DROP ROLE exercise_catalog_rls_tester; "
                "EXCEPTION WHEN OTHERS THEN NULL; "
                "END $$"
            )
        )
        cleanup.commit()
        cleanup.close()
        engine.dispose()
