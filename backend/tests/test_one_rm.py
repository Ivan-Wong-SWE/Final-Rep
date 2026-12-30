"""Unit, API, and PostgreSQL RLS tests for Feature 7 1RM estimates."""

import os
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1/test_only"
)
os.environ.setdefault("SUPABASE_URL", "https://project.example.test")

from app import db, security
from app.config import Settings
from app.main import create_app
from app.models.analysis import AnalysisStatus, SetAnalysis
from app.models.exercise import Exercise, LoadModel
from app.models.workout import WorkoutSession, WorkoutSet
from app.one_rm import user_session
from app.one_rm_formulas import (
    MODIFIED_EPLEY_DIVISOR,
    STANDARD_EPLEY_DIVISOR,
    FormulaKind,
    calculate_one_rm,
    evaluate_set_inclusion,
    resolve_one_rm_spec,
)

USER_ID = "0f2a6a17-a5cf-4e84-a635-33b201c01d4a"
OTHER_USER_ID = "82e1b08f-4be8-4c8f-9e82-9e4ac86b702f"
BEARER = {"Authorization": "Bearer valid"}
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

MUSCLE_UP_ID = UUID("5f000001-0000-4000-8000-000000000001")
PULL_UP_ID = UUID("5f000002-0000-4000-8000-000000000002")
DIP_ID = UUID("5f000003-0000-4000-8000-000000000003")
SQUAT_ID = UUID("5f000004-0000-4000-8000-000000000004")
BENCH_PRESS_ID = UUID("5f000005-0000-4000-8000-000000000005")
DEADLIFT_ID = UUID("5f000006-0000-4000-8000-000000000006")

CUSTOM_CALI_ID = UUID("7f000001-0000-4000-8000-000000000001")
CUSTOM_WEIGHTS_ID = UUID("7f000002-0000-4000-8000-000000000002")
WORKOUT_ID = UUID("1aa2a6b5-0243-4536-b929-d10c2254d064")
OTHER_WORKOUT_ID = UUID("1aa2a6b5-0243-4536-b929-d10c2254d065")
SET_ID = UUID("0672daab-a59a-409a-a114-79572ca48994")


class FakeResult:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None


class FakeSession:
    def __init__(self, results=()):
        self.results = list(results)

    def execute(self, _statement):
        return self.results.pop(0)


def make_app(monkeypatch, *results, caller_id=USER_ID):
    app = create_app(
        Settings(
            database_url="postgresql+psycopg://test:test@localhost/test_only",
            supabase_url="https://project.example.test",
        )
    )

    async def allow_rate_limit():
        return None

    monkeypatch.setattr(security, "verified_user_id", lambda _token: caller_id)
    app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    fake = FakeSession(results)
    app.dependency_overrides[user_session] = lambda: fake
    return app, fake


def make_exercise(
    slug="dip",
    name="Dip",
    exercise_id=DIP_ID,
    load_model=LoadModel.calisthenics,
    owner_id=None,
    archived_at=None,
):
    return Exercise(
        id=exercise_id,
        name=name,
        slug=slug,
        load_model=load_model,
        owner_id=UUID(owner_id) if owner_id else None,
        archived_at=archived_at,
    )


def make_set(
    *,
    set_id=SET_ID,
    workout_id=WORKOUT_ID,
    owner_id=USER_ID,
    exercise_id=DIP_ID,
    exercise_name="Dip",
    position=1,
    reps=5,
    weight=Decimal("20.00"),
    rpe=Decimal("8.5"),
):
    return WorkoutSet(
        id=set_id,
        workout_id=workout_id,
        owner_id=UUID(owner_id),
        exercise_id=exercise_id,
        position=position,
        reps=reps,
        weight=weight,
        rpe=rpe,
        exercise_name=exercise_name,
    )


def make_analysis(
    *,
    set_id=SET_ID,
    owner_id=USER_ID,
    exercise_slug="dip",
    status=AnalysisStatus.available,
    include_in_progress=True,
):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return SetAnalysis(
        id=uuid4(),
        set_id=set_id,
        owner_id=UUID(owner_id),
        exercise_slug=exercise_slug,
        status=status,
        include_in_progress=include_in_progress,
        unavailable_reason=(
            "low_confidence" if status == AnalysisStatus.unavailable else None
        ),
        unavailable_message=(
            "Confidence below threshold"
            if status == AnalysisStatus.unavailable
            else None
        ),
        created_at=now,
        updated_at=now,
    )


# --- Formula and classification unit tests ---


@pytest.mark.parametrize("slug", ["squat", "bench-press", "deadlift"])
def test_resolve_standard_epley_movements(slug):
    # Even squat seeded with calisthenics resolves to standard Epley / weights.
    spec = resolve_one_rm_spec(slug, LoadModel.calisthenics)
    assert spec.formula == FormulaKind.standard_epley
    assert spec.load_model == LoadModel.weights
    assert spec.divisor == STANDARD_EPLEY_DIVISOR


@pytest.mark.parametrize("slug", ["muscle-up", "pull-up-chin-up", "dip"])
def test_resolve_modified_epley_movements(slug):
    spec = resolve_one_rm_spec(slug, LoadModel.weights)
    assert spec.formula == FormulaKind.modified_epley
    assert spec.load_model == LoadModel.calisthenics
    assert spec.divisor == MODIFIED_EPLEY_DIVISOR


def test_resolve_custom_exercises_uses_load_model():
    cali = resolve_one_rm_spec("ring-dips", LoadModel.calisthenics)
    assert cali.formula == FormulaKind.modified_epley
    assert cali.load_model == LoadModel.calisthenics

    weights = resolve_one_rm_spec("ohp", LoadModel.weights)
    assert weights.formula == FormulaKind.standard_epley
    assert weights.load_model == LoadModel.weights


def test_calculate_standard_epley_and_single_rep():
    spec = resolve_one_rm_spec("bench-press", LoadModel.weights)
    five_rm = calculate_one_rm(
        reps=5, external_weight=Decimal(100), spec=spec, bodyweight=Decimal(80)
    )
    assert five_rm.estimated_1rm == Decimal("116.67")
    assert five_rm.estimated_total_1rm == Decimal("116.67")
    assert five_rm.bodyweight is None
    assert five_rm.total_load == Decimal("100.00")

    single = calculate_one_rm(reps=1, external_weight=Decimal(140), spec=spec)
    assert single.estimated_1rm == Decimal("140.00")


def test_calculate_modified_epley_calisthenics_and_bodyweight_only():
    spec = resolve_one_rm_spec("dip", LoadModel.calisthenics)
    weighted = calculate_one_rm(
        reps=5, external_weight=Decimal(40), spec=spec, bodyweight=Decimal(80)
    )
    # (80 + 40) * (1 + 5/40) = 135.00 total -> 135 - 80 = 55.00 external
    assert weighted.total_load == Decimal("120.00")
    assert weighted.estimated_total_1rm == Decimal("135.00")
    assert weighted.estimated_1rm == Decimal("55.00")

    bw_only = calculate_one_rm(
        reps=10, external_weight=Decimal(0), spec=spec, bodyweight=Decimal(80)
    )
    # 80 * (1 + 10/40) = 100.00 total -> 20.00 external
    assert bw_only.estimated_total_1rm == Decimal("100.00")
    assert bw_only.estimated_1rm == Decimal("20.00")

    single = calculate_one_rm(
        reps=1, external_weight=Decimal(60), spec=spec, bodyweight=Decimal(80)
    )
    assert single.estimated_1rm == Decimal("60.00")
    assert single.estimated_total_1rm == Decimal("140.00")


def test_calculate_rounding_uses_half_up_without_double_rounding():
    spec = resolve_one_rm_spec("pull-up-chin-up", LoadModel.calisthenics)
    # (77.33 + 15.25) * (1 + 7/40) = 92.58 * 1.175 = 108.7815 -> -77.33 = 31.4515
    result = calculate_one_rm(
        reps=7,
        external_weight=Decimal("15.25"),
        spec=spec,
        bodyweight=Decimal("77.33"),
    )
    assert result.estimated_total_1rm == Decimal("108.78")
    assert result.estimated_1rm == Decimal("31.45")

    weights_spec = resolve_one_rm_spec("deadlift", LoadModel.weights)
    # 100 * (1 + 1/30) not used; 105 * (1 + 3/30) = 115.50
    half_up = calculate_one_rm(reps=3, external_weight=Decimal(105), spec=weights_spec)
    assert half_up.estimated_1rm == Decimal("115.50")


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"reps": 0, "external_weight": Decimal(100)}, "reps must be between"),
        ({"reps": 31, "external_weight": Decimal(100)}, "reps must be between"),
        ({"reps": 5, "external_weight": Decimal(-10)}, "non-negative"),
        ({"reps": 5, "external_weight": Decimal("NaN")}, "finite"),
        ({"reps": 5, "external_weight": Decimal(0)}, "greater than 0"),
    ],
)
def test_calculate_weights_rejects_invalid_inputs(kwargs, match):
    spec = resolve_one_rm_spec("squat", LoadModel.weights)
    with pytest.raises(ValueError, match=match):
        calculate_one_rm(spec=spec, **kwargs)


def test_calculate_rejects_bool_reps():
    spec = resolve_one_rm_spec("squat", LoadModel.weights)
    with pytest.raises(TypeError, match="integer"):
        calculate_one_rm(reps=True, external_weight=Decimal(100), spec=spec)


@pytest.mark.parametrize(
    ("bodyweight", "match"),
    [
        (None, "bodyweight is required"),
        (Decimal(0), "bodyweight must be"),
        (Decimal(-70), "bodyweight must be"),
        (Decimal(501), "bodyweight must be"),
        (Decimal("Infinity"), "bodyweight must be"),
    ],
)
def test_calculate_calisthenics_rejects_invalid_bodyweight(bodyweight, match):
    spec = resolve_one_rm_spec("dip", LoadModel.calisthenics)
    with pytest.raises(ValueError, match=match):
        calculate_one_rm(
            reps=5, external_weight=Decimal(20), spec=spec, bodyweight=bodyweight
        )


def test_evaluate_set_inclusion_matrix():
    assert evaluate_set_inclusion(None, None).included is True
    assert evaluate_set_inclusion(None, None, include_manual=False).included is True
    assert evaluate_set_inclusion(AnalysisStatus.available, True).included is True

    avail_off = evaluate_set_inclusion(AnalysisStatus.available, False)
    assert avail_off.included is False
    assert avail_off.reason == "progress_excluded"

    unavail = evaluate_set_inclusion(AnalysisStatus.unavailable, False)
    assert unavail.included is False
    assert unavail.reason == "analysis_unavailable"

    assert evaluate_set_inclusion(AnalysisStatus.manual, True).included is True

    manual_flag_off = evaluate_set_inclusion(AnalysisStatus.manual, False)
    assert manual_flag_off.included is False
    assert manual_flag_off.reason == "manual_excluded"

    manual_query_off = evaluate_set_inclusion(
        AnalysisStatus.manual, True, include_manual=False
    )
    assert manual_query_off.included is False
    assert manual_query_off.reason == "manual_excluded"


# --- API endpoint tests ---


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("POST", "/1rm/estimate", {"load_model": "weights", "reps": 5, "weight": 100}),
        ("GET", f"/exercises/{BENCH_PRESS_ID}/1rm", None),
        ("GET", f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/1rm", None),
    ],
)
def test_one_rm_endpoints_require_authentication(method, path, payload):
    app = create_app(
        Settings(
            database_url="postgresql+psycopg://test:test@localhost/test_only",
            supabase_url="https://project.example.test",
        )
    )

    async def allow_rate_limit():
        return None

    app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    response = TestClient(app).request(method, path, json=payload)
    assert response.status_code == 401


def test_estimate_endpoint_for_seeded_and_custom_exercises(monkeypatch):
    # Seeded squat overrides DB calisthenics load_model to weights/standard Epley.
    squat_app, _ = make_app(
        monkeypatch,
        FakeResult(
            [
                make_exercise(
                    slug="squat",
                    name="Squat",
                    exercise_id=SQUAT_ID,
                    load_model=LoadModel.calisthenics,
                )
            ]
        ),
    )
    squat_resp = TestClient(squat_app).post(
        "/1rm/estimate",
        headers=BEARER,
        json={"exercise_id": str(SQUAT_ID), "reps": 5, "weight": 100},
    )
    assert squat_resp.status_code == 200
    body = squat_resp.json()
    assert body["formula"] == "standard_epley"
    assert body["load_model"] == "weights"
    assert Decimal(body["estimated_1rm"]) == Decimal("116.67")
    assert body["bodyweight"] is None

    # Seeded dip uses modified Epley and subtracts bodyweight.
    dip_app, _ = make_app(
        monkeypatch,
        FakeResult([make_exercise("dip", "Dip", DIP_ID, LoadModel.calisthenics)]),
    )
    dip_resp = TestClient(dip_app).post(
        "/1rm/estimate",
        headers=BEARER,
        json={
            "exercise_id": str(DIP_ID),
            "reps": 8,
            "weight": 20,
            "bodyweight": 80,
        },
    )
    assert dip_resp.status_code == 200
    dip_body = dip_resp.json()
    assert dip_body["formula"] == "modified_epley"
    assert dip_body["load_model"] == "calisthenics"
    # (80 + 20) * (1 + 8/40) = 120.00 -> 120 - 80 = 40.00
    assert Decimal(dip_body["estimated_total_1rm"]) == Decimal("120.00")
    assert Decimal(dip_body["estimated_1rm"]) == Decimal("40.00")

    # Ad-hoc calisthenics preview with 0 external load.
    adhoc_app, _ = make_app(monkeypatch)
    adhoc_resp = TestClient(adhoc_app).post(
        "/1rm/estimate",
        headers=BEARER,
        json={
            "load_model": "calisthenics",
            "reps": 10,
            "weight": 0,
            "bodyweight": 80,
        },
    )
    assert adhoc_resp.status_code == 200
    assert Decimal(adhoc_resp.json()["estimated_1rm"]) == Decimal("20.00")


def test_estimate_endpoint_rejects_bad_inputs_and_other_users_exercise(monkeypatch):
    app, _ = make_app(monkeypatch)
    client = TestClient(app)

    missing_selector = client.post(
        "/1rm/estimate", headers=BEARER, json={"reps": 5, "weight": 100}
    )
    assert missing_selector.status_code == 422

    missing_bw = client.post(
        "/1rm/estimate",
        headers=BEARER,
        json={"load_model": "calisthenics", "reps": 5, "weight": 20},
    )
    assert missing_bw.status_code == 422

    zero_weight = client.post(
        "/1rm/estimate",
        headers=BEARER,
        json={"load_model": "weights", "reps": 5, "weight": 0},
    )
    assert zero_weight.status_code == 422

    bad_reps = client.post(
        "/1rm/estimate",
        headers=BEARER,
        json={"load_model": "weights", "reps": 31, "weight": 100},
    )
    assert bad_reps.status_code == 422

    # Another user's private custom exercise is hidden with 404.
    other_app, _ = make_app(
        monkeypatch,
        FakeResult(
            [
                make_exercise(
                    slug="secret-dip",
                    name="Secret Dip",
                    exercise_id=CUSTOM_CALI_ID,
                    load_model=LoadModel.calisthenics,
                    owner_id=OTHER_USER_ID,
                )
            ]
        ),
    )
    hidden = TestClient(other_app).post(
        "/1rm/estimate",
        headers=BEARER,
        json={
            "exercise_id": str(CUSTOM_CALI_ID),
            "reps": 5,
            "weight": 10,
            "bodyweight": 80,
        },
    )
    assert hidden.status_code == 404


def test_exercise_one_rm_computes_best_and_respects_exclusions(monkeypatch):
    newer_ts = datetime(2026, 2, 1, tzinfo=UTC)
    older_ts = datetime(2026, 1, 1, tzinfo=UTC)
    set_valid = make_set(set_id=uuid4(), reps=5, weight=Decimal("20.00"), position=1)
    set_manual_included = make_set(
        set_id=uuid4(), reps=5, weight=Decimal("40.00"), position=2
    )
    set_manual_excluded = make_set(
        set_id=uuid4(), reps=5, weight=Decimal("60.00"), position=3
    )
    set_unavailable = make_set(
        set_id=uuid4(), reps=5, weight=Decimal("80.00"), position=4
    )
    set_bad_reps = make_set(
        set_id=uuid4(), reps=35, weight=Decimal("10.00"), position=5
    )
    dip = make_exercise("dip", "Dip", DIP_ID, LoadModel.calisthenics)

    rows = [
        (
            set_bad_reps,
            newer_ts,
            None,
        ),
        (
            set_unavailable,
            newer_ts,
            make_analysis(
                set_id=set_unavailable.id,
                status=AnalysisStatus.unavailable,
                include_in_progress=False,
            ),
        ),
        (
            set_manual_excluded,
            newer_ts,
            make_analysis(
                set_id=set_manual_excluded.id,
                status=AnalysisStatus.manual,
                include_in_progress=False,
            ),
        ),
        (
            set_manual_included,
            newer_ts,
            make_analysis(
                set_id=set_manual_included.id,
                status=AnalysisStatus.manual,
                include_in_progress=True,
            ),
        ),
        (
            set_valid,
            older_ts,
            make_analysis(
                set_id=set_valid.id,
                status=AnalysisStatus.available,
                include_in_progress=True,
            ),
        ),
    ]

    app_with_manual, _ = make_app(monkeypatch, FakeResult([dip]), FakeResult(rows))
    resp = TestClient(app_with_manual).get(
        f"/exercises/{DIP_ID}/1rm?bodyweight=80&limit=1", headers=BEARER
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["formula"] == "modified_epley"
    assert data["excluded_count"] == 3
    assert data["excluded_by_reason"] == {
        "analysis_unavailable": 1,
        "invalid_input": 1,
        "manual_excluded": 1,
    }
    # limit=1 caps estimates list while best_estimate reflects eligible sets.
    assert len(data["estimates"]) == 1
    assert data["best_estimate"]["set_id"] == str(set_manual_included.id)
    assert Decimal(data["best_estimate"]["estimated_1rm"]) == Decimal("55.00")

    # Query param include_manual=false excludes manual sets even if flag is true.
    app_no_manual, _ = make_app(monkeypatch, FakeResult([dip]), FakeResult(rows))
    resp_no_manual = TestClient(app_no_manual).get(
        f"/exercises/{DIP_ID}/1rm?bodyweight=80&include_manual=false",
        headers=BEARER,
    )
    assert resp_no_manual.status_code == 200
    data_no_manual = resp_no_manual.json()
    assert data_no_manual["excluded_count"] == 4
    assert data_no_manual["excluded_by_reason"]["manual_excluded"] == 2
    assert data_no_manual["best_estimate"]["set_id"] == str(set_valid.id)
    assert Decimal(data_no_manual["best_estimate"]["estimated_1rm"]) == Decimal("32.50")


def test_exercise_one_rm_negative_cases(monkeypatch):
    dip = make_exercise("dip", "Dip", DIP_ID, LoadModel.calisthenics)
    app_no_bw, _ = make_app(monkeypatch, FakeResult([dip]))
    missing_bw = TestClient(app_no_bw).get(f"/exercises/{DIP_ID}/1rm", headers=BEARER)
    assert missing_bw.status_code == 422

    app_bad_bw, _ = make_app(monkeypatch)
    nan_bw = TestClient(app_bad_bw).get(
        f"/exercises/{DIP_ID}/1rm?bodyweight=NaN", headers=BEARER
    )
    assert nan_bw.status_code == 422

    app_malformed, _ = make_app(monkeypatch)
    bad_id = TestClient(app_malformed).get("/exercises/not-a-uuid/1rm", headers=BEARER)
    assert bad_id.status_code == 404

    app_other, _ = make_app(monkeypatch, FakeResult([]))
    hidden = TestClient(app_other).get(
        f"/exercises/{CUSTOM_CALI_ID}/1rm?bodyweight=80", headers=BEARER
    )
    assert hidden.status_code == 404


def test_set_one_rm_endpoint_included_excluded_and_negative_cases(monkeypatch):
    deadlift_set = make_set(
        exercise_id=DEADLIFT_ID,
        exercise_name="Deadlift",
        reps=5,
        weight=Decimal("180.00"),
    )
    deadlift = make_exercise("deadlift", "Deadlift", DEADLIFT_ID, LoadModel.weights)
    app_ok, _ = make_app(
        monkeypatch,
        FakeResult([deadlift_set]),
        FakeResult([deadlift]),
        FakeResult([]),
    )
    ok = TestClient(app_ok).get(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/1rm", headers=BEARER
    )
    assert ok.status_code == 200
    assert ok.json()["included"] is True
    assert ok.json()["estimate"]["formula"] == "standard_epley"
    # 180 * (1 + 5/30) = 210.00
    assert Decimal(ok.json()["estimate"]["estimated_1rm"]) == Decimal("210.00")

    # Archived custom exercise still computes 1RM for historical set.
    archived_custom = make_exercise(
        slug="old-dip",
        name="Old Dip",
        exercise_id=CUSTOM_CALI_ID,
        load_model=LoadModel.calisthenics,
        owner_id=USER_ID,
        archived_at=datetime(2026, 2, 1, tzinfo=UTC),
    )
    old_set = make_set(
        exercise_id=CUSTOM_CALI_ID,
        exercise_name="Old Dip",
        reps=5,
        weight=Decimal("40.00"),
    )
    manual_excluded = make_analysis(
        status=AnalysisStatus.manual, include_in_progress=False
    )
    app_excluded, _ = make_app(
        monkeypatch,
        FakeResult([old_set]),
        FakeResult([archived_custom]),
        FakeResult([manual_excluded]),
    )
    excluded = TestClient(app_excluded).get(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/1rm?bodyweight=80", headers=BEARER
    )
    assert excluded.status_code == 200
    assert excluded.json()["included"] is False
    assert excluded.json()["excluded_reason"] == "manual_excluded"
    assert excluded.json()["estimate"] is None

    # Wrong user / missing set -> 404.
    app_other, _ = make_app(monkeypatch, FakeResult([]))
    hidden = TestClient(app_other).get(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/1rm", headers=BEARER
    )
    assert hidden.status_code == 404

    # Malformed UUID -> 404.
    app_bad, _ = make_app(monkeypatch)
    bad = TestClient(app_bad).get("/workouts/bad/sets/also-bad/1rm", headers=BEARER)
    assert bad.status_code == 404


# --- PostgreSQL RLS integration test ---


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_one_rm_endpoints_respect_rls_and_manual_exclusion(monkeypatch):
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
            "CREATE ROLE one_rm_rls_tester; "
            "EXCEPTION WHEN duplicate_object THEN NULL; "
            "END $$"
        )
    )
    setup.execute(
        text(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON "
            "exercises, workout_sessions, workout_sets, set_analyses "
            "TO one_rm_rls_tester"
        )
    )
    setup.commit()
    setup.close()

    def rls_session_for(uid: str):
        def _dep():
            gen = db.get_user_session(uid)
            sess = next(gen)
            sess.execute(text("SET LOCAL ROLE one_rm_rls_tester"))
            try:
                yield sess
            finally:
                try:
                    next(gen)
                except StopIteration:
                    pass

        return _dep

    def build_rls_app(uid: str):
        test_app = create_app(
            Settings(
                database_url=TEST_DATABASE_URL,
                supabase_url="https://project.example.test",
            )
        )

        async def allow_rate_limit():
            return None

        monkeypatch.setattr(security, "verified_user_id", lambda _token: uid)
        test_app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
        test_app.dependency_overrides[user_session] = rls_session_for(uid)
        return test_app

    user_a_dip_valid = uuid4()
    user_a_dip_manual_in = uuid4()
    user_a_dip_manual_out = uuid4()
    user_a_dip_unavail = uuid4()
    user_a_squat = uuid4()
    user_b_dip = uuid4()
    user_b_custom = uuid4()

    try:
        # Seed User A data under RLS role.
        gen_a = db.get_user_session(USER_ID)
        sess_a = next(gen_a)
        sess_a.execute(text("SET LOCAL ROLE one_rm_rls_tester"))
        sess_a.add(
            WorkoutSession(
                id=WORKOUT_ID,
                owner_id=UUID(USER_ID),
                started_at=datetime(2026, 3, 1, tzinfo=UTC),
            )
        )
        sess_a.flush()
        sess_a.add_all(
            [
                make_set(
                    set_id=user_a_dip_valid,
                    workout_id=WORKOUT_ID,
                    owner_id=USER_ID,
                    exercise_id=DIP_ID,
                    exercise_name="Dip",
                    position=1,
                    reps=5,
                    weight=Decimal("20.00"),
                ),
                make_set(
                    set_id=user_a_dip_manual_in,
                    workout_id=WORKOUT_ID,
                    owner_id=USER_ID,
                    exercise_id=DIP_ID,
                    exercise_name="Dip",
                    position=2,
                    reps=5,
                    weight=Decimal("40.00"),
                ),
                make_set(
                    set_id=user_a_dip_manual_out,
                    workout_id=WORKOUT_ID,
                    owner_id=USER_ID,
                    exercise_id=DIP_ID,
                    exercise_name="Dip",
                    position=3,
                    reps=5,
                    weight=Decimal("60.00"),
                ),
                make_set(
                    set_id=user_a_dip_unavail,
                    workout_id=WORKOUT_ID,
                    owner_id=USER_ID,
                    exercise_id=DIP_ID,
                    exercise_name="Dip",
                    position=4,
                    reps=5,
                    weight=Decimal("90.00"),
                ),
                make_set(
                    set_id=user_a_squat,
                    workout_id=WORKOUT_ID,
                    owner_id=USER_ID,
                    exercise_id=SQUAT_ID,
                    exercise_name="Squat",
                    position=5,
                    reps=5,
                    weight=Decimal("100.00"),
                ),
            ]
        )
        sess_a.flush()
        sess_a.add_all(
            [
                make_analysis(
                    set_id=user_a_dip_valid,
                    owner_id=USER_ID,
                    status=AnalysisStatus.available,
                    include_in_progress=True,
                ),
                make_analysis(
                    set_id=user_a_dip_manual_in,
                    owner_id=USER_ID,
                    status=AnalysisStatus.manual,
                    include_in_progress=True,
                ),
                make_analysis(
                    set_id=user_a_dip_manual_out,
                    owner_id=USER_ID,
                    status=AnalysisStatus.manual,
                    include_in_progress=False,
                ),
                make_analysis(
                    set_id=user_a_dip_unavail,
                    owner_id=USER_ID,
                    status=AnalysisStatus.unavailable,
                    include_in_progress=False,
                ),
            ]
        )
        with pytest.raises(StopIteration):
            next(gen_a)

        # Seed User B data (heavier dip + private custom exercise).
        gen_b = db.get_user_session(OTHER_USER_ID)
        sess_b = next(gen_b)
        sess_b.execute(text("SET LOCAL ROLE one_rm_rls_tester"))
        sess_b.add(
            Exercise(
                id=user_b_custom,
                name="User B Secret Dip",
                slug=f"user-b-secret-dip-{user_b_custom}",
                load_model=LoadModel.calisthenics,
                owner_id=UUID(OTHER_USER_ID),
            )
        )
        sess_b.add(
            WorkoutSession(
                id=OTHER_WORKOUT_ID,
                owner_id=UUID(OTHER_USER_ID),
                started_at=datetime(2026, 3, 2, tzinfo=UTC),
            )
        )
        sess_b.flush()
        sess_b.add(
            make_set(
                set_id=user_b_dip,
                workout_id=OTHER_WORKOUT_ID,
                owner_id=OTHER_USER_ID,
                exercise_id=DIP_ID,
                exercise_name="Dip",
                position=1,
                reps=5,
                weight=Decimal("120.00"),
            )
        )
        with pytest.raises(StopIteration):
            next(gen_b)

        client_a = TestClient(build_rls_app(USER_ID))

        # User A sees only their own dip sets (never User B's 120 kg dip).
        dip_resp = client_a.get(
            f"/exercises/{DIP_ID}/1rm?bodyweight=80", headers=BEARER
        )
        assert dip_resp.status_code == 200
        dip_data = dip_resp.json()
        assert len(dip_data["estimates"]) == 2
        assert dip_data["best_estimate"]["set_id"] == str(user_a_dip_manual_in)
        assert Decimal(dip_data["best_estimate"]["estimated_1rm"]) == Decimal("55.00")
        assert dip_data["excluded_by_reason"] == {
            "analysis_unavailable": 1,
            "manual_excluded": 1,
        }

        # Excluding manual sets drops best estimate to the available-analysis set.
        no_manual = client_a.get(
            f"/exercises/{DIP_ID}/1rm?bodyweight=80&include_manual=false",
            headers=BEARER,
        )
        assert no_manual.status_code == 200
        assert no_manual.json()["best_estimate"]["set_id"] == str(user_a_dip_valid)
        assert Decimal(no_manual.json()["best_estimate"]["estimated_1rm"]) == Decimal(
            "32.50"
        )

        # Seeded squat computes standard Epley without requiring bodyweight.
        squat_resp = client_a.get(f"/exercises/{SQUAT_ID}/1rm", headers=BEARER)
        assert squat_resp.status_code == 200
        assert squat_resp.json()["formula"] == "standard_epley"
        assert squat_resp.json()["load_model"] == "weights"
        assert Decimal(squat_resp.json()["best_estimate"]["estimated_1rm"]) == Decimal(
            "116.67"
        )

        # User A cannot read User B's custom exercise or User B's set.
        assert (
            client_a.get(
                f"/exercises/{user_b_custom}/1rm?bodyweight=80", headers=BEARER
            ).status_code
            == 404
        )
        assert (
            client_a.get(
                f"/workouts/{OTHER_WORKOUT_ID}/sets/{user_b_dip}/1rm?bodyweight=80",
                headers=BEARER,
            ).status_code
            == 404
        )
    finally:
        cleanup = engine.connect()
        for uid in (USER_ID, OTHER_USER_ID):
            cleanup.execute(
                text("SELECT set_config('app.user_id', :owner_id, false)"),
                {"owner_id": uid},
            )
            cleanup.execute(
                text("DELETE FROM workout_sessions WHERE owner_id = :owner_id"),
                {"owner_id": uid},
            )
            cleanup.execute(
                text("DELETE FROM exercises WHERE owner_id = :owner_id"),
                {"owner_id": uid},
            )
        cleanup.execute(
            text(
                "DO $$ BEGIN DROP ROLE one_rm_rls_tester; "
                "EXCEPTION WHEN OTHERS THEN NULL; END $$"
            )
        )
        cleanup.commit()
        cleanup.close()
        engine.dispose()
