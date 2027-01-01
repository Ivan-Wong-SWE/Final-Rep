"""Unit, API, and RLS tests for per-set movement analysis."""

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
from app.analysis import user_session
from app.analysis_rules import RULE_SPECS, RepMeasurement, evaluate_set_analysis
from app.config import Settings
from app.main import create_app
from app.models.analysis import AnalysisStatus, SetAnalysis
from app.models.exercise import Exercise, LoadModel
from app.models.workout import WorkoutSession, WorkoutSet
from app.types import JointPixelMeasurement

USER_ID = "0f2a6a17-a5cf-4e84-a635-33b201c01d4a"
OTHER_USER_ID = "82e1b08f-4be8-4c8f-9e82-9e4ac86b702f"
BEARER = {"Authorization": "Bearer valid"}
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

WORKOUT_ID = UUID("1aa2a6b5-0243-4536-b929-d10c2254d064")
SET_ID = UUID("0672daab-a59a-409a-a114-79572ca48994")
ANALYSIS_ID = UUID("2b8e2f4a-1111-4444-8888-000000000001")
DIP_ID = UUID("5f000003-0000-4000-8000-000000000003")
DEADLIFT_ID = UUID("5f000006-0000-4000-8000-000000000006")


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
        self.added = []
        self.deleted = []

    def execute(self, _statement):
        return self.results.pop(0)

    def add(self, row):
        self.added.append(row)

    def delete(self, row):
        self.deleted.append(row)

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
    fake = FakeSession(results)
    app.dependency_overrides[user_session] = lambda: fake
    return app, fake


def make_workout(owner_id=USER_ID):
    return WorkoutSession(
        id=WORKOUT_ID,
        owner_id=UUID(owner_id),
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        sets=[],
    )


def make_set(owner_id=USER_ID, exercise_id=DIP_ID, exercise_name="Dip"):
    return WorkoutSet(
        id=SET_ID,
        workout_id=WORKOUT_ID,
        owner_id=UUID(owner_id),
        exercise_id=exercise_id,
        position=1,
        reps=5,
        weight=Decimal("20.00"),
        rpe=Decimal("8.5"),
        exercise_name=exercise_name,
    )


def make_exercise(slug="dip", exercise_id=DIP_ID, load_model=LoadModel.calisthenics):
    return Exercise(
        id=exercise_id,
        name=slug,
        slug=slug,
        load_model=load_model,
        owner_id=None,
    )


def make_analysis(
    owner_id=USER_ID,
    exercise_slug="dip",
    status=AnalysisStatus.available,
    include_in_progress=True,
    unavailable_reason=None,
    unavailable_message=None,
    validated_reps=5,
):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return SetAnalysis(
        id=ANALYSIS_ID,
        set_id=SET_ID,
        owner_id=UUID(owner_id),
        exercise_slug=exercise_slug,
        status=status,
        include_in_progress=include_in_progress,
        unavailable_reason=unavailable_reason,
        unavailable_message=unavailable_message,
        validated_reps=validated_reps,
        rom_passed_reps=5 if status == AnalysisStatus.available else None,
        primary_angle_deg=Decimal("88.00"),
        secondary_angle_deg=Decimal("52.00"),
        hip_travel=Decimal("0.4200"),
        rep_speed_mps=Decimal("0.6500"),
        confidence=Decimal("0.920"),
        rule_checks={"rulebook": "FinalRep"},
        feedback="All reps valid.",
        created_at=now,
        updated_at=now,
    )


# --- Rulebook unit tests ---


def test_evaluate_dip_valid_with_hip_travel_and_optional_speed():
    result = evaluate_set_analysis(
        "dip",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(176),
                bottom_primary_angle_deg=Decimal(85),
                end_primary_angle_deg=Decimal(175),
                secondary_angle_deg=Decimal(50),
                hip_travel=Decimal("0.45"),
                rep_speed_mps=Decimal("0.62"),
                confidence=Decimal("0.91"),
                shoulder_below_elbow=True,
            )
        ],
    )
    assert result.status == AnalysisStatus.available
    assert result.include_in_progress is True
    assert result.validated_reps == 1
    assert result.rom_passed_reps == 1
    assert result.hip_travel == Decimal("0.45")
    assert result.rep_speed_mps == Decimal("0.6200")


def test_evaluate_dip_without_hip_travel_is_unavailable():
    result = evaluate_set_analysis(
        "dip",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(176),
                bottom_primary_angle_deg=Decimal(85),
                end_primary_angle_deg=Decimal(175),
                secondary_angle_deg=Decimal(50),
                shoulder_below_elbow=True,
            )
        ],
    )
    assert result.status == AnalysisStatus.unavailable
    assert result.include_in_progress is False
    assert result.unavailable_reason == "missing_required_joints"
    assert result.unavailable_message is not None
    assert "hip_travel" in result.unavailable_message
    assert result.validated_reps is None


def test_evaluate_pull_up_requires_hip_travel_and_chin_over_bar():
    missing_hip = evaluate_set_analysis(
        "pull-up-chin-up",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(175),
                bottom_primary_angle_deg=Decimal(70),
                end_primary_angle_deg=Decimal(174),
                secondary_angle_deg=Decimal(40),
                chin_over_bar=True,
            )
        ],
    )
    assert missing_hip.status == AnalysisStatus.unavailable
    assert missing_hip.unavailable_reason == "missing_required_joints"

    failed_chin = evaluate_set_analysis(
        "pull-up-chin-up",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(175),
                bottom_primary_angle_deg=Decimal(70),
                end_primary_angle_deg=Decimal(174),
                secondary_angle_deg=Decimal(40),
                hip_travel=Decimal("0.55"),
                chin_over_bar=False,
            )
        ],
    )
    assert failed_chin.status == AnalysisStatus.available
    assert failed_chin.validated_reps == 0
    assert "chin did not clear" in (failed_chin.feedback or "")


def test_evaluate_muscle_up_valid_and_transition_failure():
    valid = evaluate_set_analysis(
        "muscle-up",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(176),
                bottom_primary_angle_deg=Decimal(78),
                end_primary_angle_deg=Decimal(175),
                secondary_angle_deg=Decimal(45),
                transition_completed=True,
                excessive_swing=False,
            )
        ],
    )
    assert valid.status == AnalysisStatus.available
    assert valid.validated_reps == 1
    assert valid.hip_travel is None

    no_transition = evaluate_set_analysis(
        "muscle-up",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(176),
                bottom_primary_angle_deg=Decimal(78),
                end_primary_angle_deg=Decimal(175),
                secondary_angle_deg=Decimal(45),
                transition_completed=False,
                excessive_swing=True,
            )
        ],
    )
    assert no_transition.validated_reps == 0
    assert "transition" in (no_transition.feedback or "")
    assert "swing" in (no_transition.feedback or "")


def test_evaluate_squat_ipf_depth_and_optional_speed():
    valid = evaluate_set_analysis(
        "squat",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(175),
                bottom_primary_angle_deg=Decimal(82),
                end_primary_angle_deg=Decimal(175),
                secondary_angle_deg=Decimal(68),
                hip_below_knee=True,
                no_downward_motion=True,
            )
        ],
    )
    assert valid.status == AnalysisStatus.available
    assert valid.validated_reps == 1
    assert valid.rep_speed_mps is None

    shallow = evaluate_set_analysis(
        "squat",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(175),
                bottom_primary_angle_deg=Decimal(105),
                end_primary_angle_deg=Decimal(175),
                secondary_angle_deg=Decimal(90),
                hip_below_knee=False,
            )
        ],
    )
    assert shallow.validated_reps == 0
    assert "hip crease" in (shallow.feedback or "")


def test_evaluate_bench_press_ipf_pause_and_contact():
    valid = evaluate_set_analysis(
        "bench-press",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(174),
                bottom_primary_angle_deg=Decimal(85),
                end_primary_angle_deg=Decimal(174),
                secondary_angle_deg=Decimal(55),
                chest_pause_detected=True,
                bench_contact_maintained=True,
                no_downward_motion=True,
            )
        ],
    )
    assert valid.status == AnalysisStatus.available
    assert valid.validated_reps == 1

    no_pause = evaluate_set_analysis(
        "bench-press",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(174),
                bottom_primary_angle_deg=Decimal(85),
                end_primary_angle_deg=Decimal(174),
                secondary_angle_deg=Decimal(55),
                chest_pause_detected=False,
                bench_contact_maintained=False,
            )
        ],
    )
    assert no_pause.validated_reps == 0
    assert "pause" in (no_pause.feedback or "")
    assert "bench" in (no_pause.feedback or "")


def test_evaluate_low_confidence_and_empty_reps_are_unavailable():
    low = evaluate_set_analysis(
        "dip",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(176),
                bottom_primary_angle_deg=Decimal(85),
                end_primary_angle_deg=Decimal(175),
                secondary_angle_deg=Decimal(50),
                hip_travel=Decimal("0.45"),
                confidence=Decimal("0.42"),
            )
        ],
    )
    assert low.status == AnalysisStatus.unavailable
    assert low.unavailable_reason == "low_confidence"
    assert low.include_in_progress is False
    assert "0.70" in (low.unavailable_message or "")

    empty = evaluate_set_analysis("squat", [])
    assert empty.status == AnalysisStatus.unavailable
    assert empty.unavailable_reason == "insufficient_frames"


def test_evaluate_deadlift_ipf_from_floor_and_rule_failures():
    valid = evaluate_set_analysis(
        "deadlift",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(70),
                bottom_primary_angle_deg=Decimal(68),
                end_primary_angle_deg=Decimal(176),
                secondary_angle_deg=Decimal(174),
                shoulders_back_at_lockout=True,
                hitching_detected=False,
                no_downward_motion=True,
                confidence=Decimal("0.93"),
            )
        ],
    )
    assert valid.status == AnalysisStatus.available
    assert valid.include_in_progress is True
    assert valid.validated_reps == 1
    assert valid.rom_passed_reps == 1
    assert valid.rule_checks["rulebook"] == "IPF"
    assert valid.rule_checks["reps"][0]["start_from_floor"] is True
    assert valid.rule_checks["reps"][0]["start_lockout"] is None

    failed = evaluate_set_analysis(
        "deadlift",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(72),
                bottom_primary_angle_deg=Decimal(70),
                end_primary_angle_deg=Decimal(158),
                secondary_angle_deg=Decimal(165),
                shoulders_back_at_lockout=False,
                hitching_detected=True,
                no_downward_motion=False,
            )
        ],
    )
    assert failed.status == AnalysisStatus.available
    assert failed.validated_reps == 0
    assert failed.feedback is not None
    assert "not locked out" in failed.feedback
    assert "shoulders not pulled back" in failed.feedback
    assert "hitching" in failed.feedback
    assert "downward bar motion" in failed.feedback


def test_evaluate_velocity_scales_selected_joint_pixels_by_user_height():
    result = evaluate_set_analysis(
        "squat",
        [
            RepMeasurement(
                start_primary_angle_deg=Decimal(175),
                bottom_primary_angle_deg=Decimal(82),
                end_primary_angle_deg=Decimal(175),
                secondary_angle_deg=Decimal(68),
                hip_below_knee=True,
                joint_pixel_paths={
                    "hip": JointPixelMeasurement(
                        start_x_px=Decimal(0),
                        start_y_px=Decimal(100),
                        end_x_px=Decimal(0),
                        end_y_px=Decimal(400),
                        body_height_px=Decimal(600),
                        duration_seconds=Decimal("0.5"),
                    ),
                    "wrist": JointPixelMeasurement(
                        start_x_px=Decimal(0),
                        start_y_px=Decimal(10),
                        end_x_px=Decimal(0),
                        end_y_px=Decimal(20),
                        body_height_px=Decimal(600),
                        duration_seconds=Decimal("0.5"),
                    ),
                },
            )
        ],
        user_height_cm=Decimal(180),
    )
    assert result.rep_speed_mps == Decimal("1.8000")
    assert result.rule_checks["velocity_joint"] == "hip"
    assert result.rule_checks["reps"][0]["rep_speed_mps"] == 1.8


def test_evaluate_rejects_unsupported_exercise():
    with pytest.raises(ValueError, match="Unsupported exercise"):
        evaluate_set_analysis("overhead-press", [])


# --- API endpoint tests ---


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", f"/workouts/{WORKOUT_ID}/analyses", None),
        ("GET", f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis", None),
        (
            "PUT",
            f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
            {"status": "manual"},
        ),
        (
            "PATCH",
            f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
            {"include_in_progress": False},
        ),
        ("DELETE", f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis", None),
        (
            "POST",
            f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis/evaluate",
            {"reps": []},
        ),
    ],
)
def test_analysis_endpoints_require_authentication(method, path, payload):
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


def test_list_workout_analyses_returns_owned_rows(monkeypatch):
    app, _fake = make_app(
        monkeypatch,
        FakeResult([make_workout()]),
        FakeResult([make_analysis()]),
    )
    response = TestClient(app).get(f"/workouts/{WORKOUT_ID}/analyses", headers=BEARER)
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["exercise_slug"] == "dip"
    assert response.json()[0]["status"] == "available"


def test_list_workout_analyses_hides_other_users_workout(monkeypatch):
    app, _fake = make_app(monkeypatch, FakeResult([]))
    response = TestClient(app).get(f"/workouts/{WORKOUT_ID}/analyses", headers=BEARER)
    assert response.status_code == 404


def test_get_set_analysis_returns_row_and_404_for_other_user(monkeypatch):
    app, _fake = make_app(
        monkeypatch,
        FakeResult([make_set()]),
        FakeResult([make_analysis()]),
    )
    ok = TestClient(app).get(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis", headers=BEARER
    )
    assert ok.status_code == 200
    assert ok.json()["validated_reps"] == 5

    other_app, _ = make_app(monkeypatch, FakeResult([]))
    hidden = TestClient(other_app).get(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis", headers=BEARER
    )
    assert hidden.status_code == 404


def test_upsert_manual_analysis_and_toggle_progress_exclusion(monkeypatch):
    app, fake = make_app(
        monkeypatch,
        FakeResult([make_set()]),
        FakeResult([make_exercise("dip")]),
        FakeResult([]),
    )
    created = TestClient(app).put(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
        headers=BEARER,
        json={
            "status": "manual",
            "include_in_progress": False,
            "rom_passed_reps": 4,
            "primary_angle_deg": 90,
            "secondary_angle_deg": 55,
            "hip_travel": 0.4,
            "rep_speed_mps": 0.5,
            "feedback": "Self-recorded values",
        },
    )
    assert created.status_code == 200
    assert created.json()["status"] == "manual"
    assert created.json()["include_in_progress"] is False
    assert created.json()["validated_reps"] is None
    assert fake.added[0].owner_id == UUID(USER_ID)


def test_upsert_rejects_bad_status_payloads_and_unsupported_exercise(monkeypatch):
    app, _ = make_app(monkeypatch)
    client = TestClient(app)

    no_reason = client.put(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
        headers=BEARER,
        json={"status": "unavailable"},
    )
    assert no_reason.status_code == 422

    unavailable_in_progress = client.put(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
        headers=BEARER,
        json={
            "status": "unavailable",
            "unavailable_reason": "low_confidence",
            "unavailable_message": "Confidence below threshold",
            "include_in_progress": True,
        },
    )
    assert unavailable_in_progress.status_code == 422

    manual_with_validated = client.put(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
        headers=BEARER,
        json={"status": "manual", "validated_reps": 3},
    )
    assert manual_with_validated.status_code == 422

    ohp_id = UUID("5f000099-0000-4000-8000-000000000099")
    unsupported_app, _ = make_app(
        monkeypatch,
        FakeResult([make_set(exercise_id=ohp_id, exercise_name="Overhead Press")]),
        FakeResult([make_exercise("overhead-press", ohp_id, LoadModel.weights)]),
    )
    unsupported = TestClient(unsupported_app).put(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
        headers=BEARER,
        json={"status": "manual"},
    )
    assert unsupported.status_code == 422


def test_evaluate_endpoint_supports_deadlift(monkeypatch):
    deadlift_app, _ = make_app(
        monkeypatch,
        FakeResult([make_set(exercise_id=DEADLIFT_ID, exercise_name="Deadlift")]),
        FakeResult([make_exercise("deadlift", DEADLIFT_ID, LoadModel.weights)]),
        FakeResult([]),
    )
    resp = TestClient(deadlift_app).post(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis/evaluate",
        headers=BEARER,
        json={
            "user_height_cm": 180,
            "confidence": 0.91,
            "reps": [
                {
                    "start_primary_angle_deg": 72,
                    "bottom_primary_angle_deg": 70,
                    "end_primary_angle_deg": 176,
                    "secondary_angle_deg": 174,
                    "shoulders_back_at_lockout": True,
                    "hitching_detected": False,
                    "no_downward_motion": True,
                    "joint_pixel_paths": {
                        "hip": {
                            "start_x_px": 0,
                            "start_y_px": 500,
                            "end_x_px": 0,
                            "end_y_px": 100,
                            "body_height_px": 600,
                            "duration_seconds": 1,
                        }
                    },
                }
            ],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["exercise_slug"] == "deadlift"
    assert resp.json()["status"] == "available"
    assert resp.json()["validated_reps"] == 1


def test_patch_analysis_toggles_progress_and_blocks_invalid_transitions(monkeypatch):
    app, _ = make_app(
        monkeypatch,
        FakeResult([make_set()]),
        FakeResult(
            [
                make_analysis(
                    status=AnalysisStatus.manual,
                    include_in_progress=True,
                    validated_reps=None,
                )
            ]
        ),
    )
    patched = TestClient(app).patch(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
        headers=BEARER,
        json={"include_in_progress": False},
    )
    assert patched.status_code == 200
    assert patched.json()["include_in_progress"] is False

    unavail_app, _ = make_app(
        monkeypatch,
        FakeResult([make_set()]),
        FakeResult(
            [
                make_analysis(
                    status=AnalysisStatus.unavailable,
                    include_in_progress=False,
                    unavailable_reason="low_confidence",
                    unavailable_message="Low confidence",
                    validated_reps=None,
                )
            ]
        ),
    )
    bad_patch = TestClient(unavail_app).patch(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis",
        headers=BEARER,
        json={"include_in_progress": True},
    )
    assert bad_patch.status_code == 422


def test_delete_analysis_preserves_set_and_returns_404_for_other_user(monkeypatch):
    app, fake = make_app(
        monkeypatch,
        FakeResult([make_set()]),
        FakeResult([make_analysis()]),
    )
    deleted = TestClient(app).delete(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis", headers=BEARER
    )
    assert deleted.status_code == 204
    assert len(fake.deleted) == 1

    other_app, _ = make_app(monkeypatch, FakeResult([]))
    hidden = TestClient(other_app).delete(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis", headers=BEARER
    )
    assert hidden.status_code == 404


def test_evaluate_endpoint_saves_unavailable_and_valid_results(monkeypatch):
    unavail_app, _ = make_app(
        monkeypatch,
        FakeResult([make_set()]),
        FakeResult([make_exercise("dip")]),
        FakeResult([]),
    )
    unavail_resp = TestClient(unavail_app).post(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis/evaluate",
        headers=BEARER,
        json={
            "user_height_cm": 180,
            "confidence": 0.4,
            "reps": [
                {
                    "start_primary_angle_deg": 176,
                    "bottom_primary_angle_deg": 86,
                    "end_primary_angle_deg": 175,
                    "secondary_angle_deg": 52,
                    "hip_travel": 0.42,
                    "shoulder_below_elbow": True,
                }
            ],
        },
    )
    assert unavail_resp.status_code == 200
    assert unavail_resp.json()["status"] == "unavailable"
    assert unavail_resp.json()["unavailable_reason"] == "low_confidence"
    assert unavail_resp.json()["include_in_progress"] is False

    valid_app, _ = make_app(
        monkeypatch,
        FakeResult([make_set()]),
        FakeResult([make_exercise("dip")]),
        FakeResult([]),
    )
    valid_resp = TestClient(valid_app).post(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis/evaluate",
        headers=BEARER,
        json={
            "user_height_cm": 180,
            "confidence": 0.92,
            "reps": [
                {
                    "start_primary_angle_deg": 176,
                    "bottom_primary_angle_deg": 86,
                    "end_primary_angle_deg": 175,
                    "secondary_angle_deg": 52,
                    "hip_travel": 0.42,
                    "rep_speed_mps": 0.61,
                    "joint_pixel_paths": {
                        "hip": {
                            "start_x_px": 0,
                            "start_y_px": 100,
                            "end_x_px": 0,
                            "end_y_px": 400,
                            "body_height_px": 600,
                            "duration_seconds": 0.5,
                        }
                    },
                    "shoulder_below_elbow": True,
                }
            ],
        },
    )
    assert valid_resp.status_code == 200
    assert valid_resp.json()["status"] == "available"
    assert valid_resp.json()["validated_reps"] == 1
    assert valid_resp.json()["include_in_progress"] is True
    assert valid_resp.json()["rep_speed_mps"] == "1.8000"


def test_evaluate_endpoint_invalidates_untrackable_velocity_only(monkeypatch):
    app, _ = make_app(
        monkeypatch,
        FakeResult([make_set()]),
        FakeResult([make_exercise("dip")]),
        FakeResult([]),
    )
    response = TestClient(app).post(
        f"/workouts/{WORKOUT_ID}/sets/{SET_ID}/analysis/evaluate",
        headers=BEARER,
        json={
            "user_height_cm": 180,
            "reps": [
                {
                    "start_primary_angle_deg": 176,
                    "bottom_primary_angle_deg": 86,
                    "end_primary_angle_deg": 175,
                    "secondary_angle_deg": 52,
                    "hip_travel": 0.42,
                    "shoulder_below_elbow": True,
                    "joint_pixel_paths": {
                        "wrist": {
                            "start_x_px": 0,
                            "start_y_px": 100,
                            "end_x_px": 0,
                            "end_y_px": 400,
                            "body_height_px": 600,
                            "duration_seconds": 0.5,
                        }
                    },
                }
            ],
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "available"
    assert response.json()["rep_speed_mps"] is None
    assert response.json()["rule_checks"]["velocity_valid"] is False


def test_velocity_joint_selection_for_all_supported_exercises():
    assert RULE_SPECS["muscle-up"].velocity_joint == "hip"
    assert RULE_SPECS["pull-up-chin-up"].velocity_joint == "hip"
    assert RULE_SPECS["dip"].velocity_joint == "hip"
    assert RULE_SPECS["squat"].velocity_joint == "hip"
    assert RULE_SPECS["bench-press"].velocity_joint == "wrist"
    assert RULE_SPECS["deadlift"].velocity_joint == "wrist"


def test_malformed_uuid_returns_404(monkeypatch):
    app, _ = make_app(monkeypatch)
    response = TestClient(app).get(
        "/workouts/not-a-uuid/sets/also-bad/analysis", headers=BEARER
    )
    assert response.status_code == 404


# --- PostgreSQL RLS and constraint integration test ---


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_set_analysis_rls_fk_and_check_constraints(monkeypatch):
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
            "CREATE ROLE set_analysis_rls_tester; "
            "EXCEPTION WHEN duplicate_object THEN NULL; "
            "END $$"
        )
    )
    setup.execute(
        text(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON "
            "workout_sessions, workout_sets, set_analyses TO set_analysis_rls_tester"
        )
    )
    setup.execute(text("GRANT SELECT ON exercises TO set_analysis_rls_tester"))
    setup.commit()
    setup.close()

    try:
        user_a = db.get_user_session(USER_ID)
        session_a = next(user_a)
        session_a.execute(text("SET LOCAL ROLE set_analysis_rls_tester"))
        session_a.add(WorkoutSession(id=WORKOUT_ID, owner_id=UUID(USER_ID)))
        session_a.flush()
        session_a.add(make_set(owner_id=USER_ID))
        session_a.flush()
        session_a.add(make_analysis(owner_id=USER_ID))
        session_a.flush()
        loaded = session_a.execute(select(SetAnalysis)).scalar_one()
        loaded.feedback = "Updated feedback"
        with pytest.raises(StopIteration):
            next(user_a)

        # User B sees nothing and cannot reference User A's set_id.
        user_b = db.get_user_session(OTHER_USER_ID)
        session_b = next(user_b)
        session_b.execute(text("SET LOCAL ROLE set_analysis_rls_tester"))
        assert session_b.execute(select(SetAnalysis)).scalars().all() == []
        session_b.add(
            SetAnalysis(
                id=UUID("2b8e2f4a-1111-4444-8888-000000000099"),
                set_id=SET_ID,
                owner_id=UUID(OTHER_USER_ID),
                exercise_slug="dip",
                status=AnalysisStatus.manual,
                include_in_progress=False,
            )
        )
        with pytest.raises(IntegrityError):
            session_b.flush()
        user_b.close()

        # Check DB constraints reject unavailable without message/reason.
        user_a_bad = db.get_user_session(USER_ID)
        session_bad = next(user_a_bad)
        session_bad.execute(text("SET LOCAL ROLE set_analysis_rls_tester"))
        row_a = session_bad.execute(select(SetAnalysis)).scalar_one()
        row_a.status = AnalysisStatus.unavailable
        row_a.validated_reps = None
        row_a.include_in_progress = True
        with pytest.raises(IntegrityError):
            session_bad.flush()
        user_a_bad.close()

        # Check constraint allows deadlift after migration 0006.
        user_a_deadlift = db.get_user_session(USER_ID)
        session_dl = next(user_a_deadlift)
        session_dl.execute(text("SET LOCAL ROLE set_analysis_rls_tester"))
        row_dl = session_dl.execute(select(SetAnalysis)).scalar_one()
        row_dl.exercise_slug = "deadlift"
        session_dl.flush()
        with pytest.raises(StopIteration):
            next(user_a_deadlift)

        # User A can delete own analysis row without deleting workout set.
        user_a_del = db.get_user_session(USER_ID)
        session_del = next(user_a_del)
        session_del.execute(text("SET LOCAL ROLE set_analysis_rls_tester"))
        row_del = session_del.execute(select(SetAnalysis)).scalar_one()
        session_del.delete(row_del)
        session_del.flush()
        assert session_del.execute(select(WorkoutSet)).scalars().all() != []
        with pytest.raises(StopIteration):
            next(user_a_del)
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
                "DO $$ BEGIN DROP ROLE set_analysis_rls_tester; "
                "EXCEPTION WHEN OTHERS THEN NULL; END $$"
            )
        )
        cleanup.commit()
        cleanup.close()
        engine.dispose()
