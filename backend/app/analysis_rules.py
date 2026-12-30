"""FinalRep and IPF rulebook evaluation for per-set movement analysis."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.models.analysis import AnalysisStatus

SUPPORTED_ANALYSIS_SLUGS: frozenset[str] = frozenset(
    {
        "muscle-up",
        "pull-up-chin-up",
        "dip",
        "squat",
        "bench-press",
        "deadlift",
    }
)

# Exercises where vertical hip travel is required for reliable analysis.
HIP_TRAVEL_REQUIRED_SLUGS: frozenset[str] = frozenset(
    {
        "pull-up-chin-up",
        "dip",
    }
)

# Matches PoseTracker.min_pose_detection_confidence (0.7) in backend/pose_tracker.py.
MIN_CONFIDENCE = Decimal("0.70")
MIN_HIP_TRAVEL = Decimal("0.10")
LOCKOUT_MIN_DEG = Decimal("165.00")


@dataclass(frozen=True)
class ExerciseRuleSpec:
    """Angle and rule metadata derived from FinalRep and IPF rulebooks."""

    rulebook: str
    primary_joint: str
    secondary_joint: str
    min_rom_deg: Decimal
    hip_travel_required: bool


RULE_SPECS: dict[str, ExerciseRuleSpec] = {
    "muscle-up": ExerciseRuleSpec(
        rulebook="FinalRep",
        primary_joint="elbow",
        secondary_joint="shoulder",
        min_rom_deg=Decimal("80.00"),
        hip_travel_required=False,
    ),
    "pull-up-chin-up": ExerciseRuleSpec(
        rulebook="FinalRep",
        primary_joint="elbow",
        secondary_joint="shoulder",
        min_rom_deg=Decimal("80.00"),
        hip_travel_required=True,
    ),
    "dip": ExerciseRuleSpec(
        rulebook="FinalRep",
        primary_joint="elbow",
        secondary_joint="shoulder",
        min_rom_deg=Decimal("80.00"),
        hip_travel_required=True,
    ),
    "squat": ExerciseRuleSpec(
        rulebook="FinalRep/IPF",
        primary_joint="knee",
        secondary_joint="hip",
        min_rom_deg=Decimal("80.00"),
        hip_travel_required=False,
    ),
    "bench-press": ExerciseRuleSpec(
        rulebook="IPF",
        primary_joint="elbow",
        secondary_joint="shoulder",
        min_rom_deg=Decimal("70.00"),
        hip_travel_required=False,
    ),
    "deadlift": ExerciseRuleSpec(
        rulebook="IPF",
        primary_joint="hip",
        secondary_joint="knee",
        min_rom_deg=Decimal("70.00"),
        hip_travel_required=False,
    ),
}


@dataclass(frozen=True)
class RepMeasurement:
    """Measured angles, travel, and rule signals for a single rep attempt."""

    start_primary_angle_deg: Decimal | None = None
    bottom_primary_angle_deg: Decimal | None = None
    end_primary_angle_deg: Decimal | None = None
    secondary_angle_deg: Decimal | None = None
    hip_travel: Decimal | None = None
    rep_speed_mps: Decimal | None = None
    confidence: Decimal | None = None
    chin_over_bar: bool | None = None
    shoulder_below_elbow: bool | None = None
    hip_below_knee: bool | None = None
    transition_completed: bool | None = None
    excessive_swing: bool | None = None
    chest_pause_detected: bool | None = None
    bench_contact_maintained: bool | None = None
    no_downward_motion: bool | None = None
    shoulders_back_at_lockout: bool | None = None
    hitching_detected: bool | None = None


@dataclass(frozen=True)
class EvaluationResult:
    """Normalized outcome ready to persist in set_analyses."""

    status: AnalysisStatus
    include_in_progress: bool
    unavailable_reason: str | None
    unavailable_message: str | None
    validated_reps: int | None
    rom_passed_reps: int | None
    primary_angle_deg: Decimal | None
    secondary_angle_deg: Decimal | None
    hip_travel: Decimal | None
    rep_speed_mps: Decimal | None
    confidence: Decimal | None
    rule_checks: dict[str, Any]
    feedback: str | None


def _unavailable(
    reason: str,
    message: str,
    spec: ExerciseRuleSpec,
    *,
    confidence: Decimal | None = None,
    primary_angle_deg: Decimal | None = None,
    secondary_angle_deg: Decimal | None = None,
    hip_travel: Decimal | None = None,
    rep_speed_mps: Decimal | None = None,
    rule_checks: dict[str, Any] | None = None,
) -> EvaluationResult:
    checks = {"rulebook": spec.rulebook, **(rule_checks or {})}
    return EvaluationResult(
        status=AnalysisStatus.unavailable,
        include_in_progress=False,
        unavailable_reason=reason,
        unavailable_message=message,
        validated_reps=None,
        rom_passed_reps=None,
        primary_angle_deg=primary_angle_deg,
        secondary_angle_deg=secondary_angle_deg,
        hip_travel=hip_travel,
        rep_speed_mps=rep_speed_mps,
        confidence=confidence,
        rule_checks=checks,
        feedback=message,
    )


def _evaluate_rep_rules(
    exercise_slug: str, rep: RepMeasurement, spec: ExerciseRuleSpec
) -> tuple[bool, bool, dict[str, Any], list[str]]:
    """Return (rom_passed, rep_valid, checks, failures) for one rep."""
    assert rep.start_primary_angle_deg is not None
    assert rep.bottom_primary_angle_deg is not None
    assert rep.end_primary_angle_deg is not None

    if exercise_slug == "deadlift":
        # IPF deadlifts begin from the floor, so lockout is required only at finish.
        rom_deg = abs(rep.end_primary_angle_deg - rep.bottom_primary_angle_deg)
        rom_passed = rom_deg >= spec.min_rom_deg
        end_lockout = rep.end_primary_angle_deg >= LOCKOUT_MIN_DEG
        shoulders_back_ok = rep.shoulders_back_at_lockout is True
        no_hitching_ok = rep.hitching_detected is not True
        no_downward_ok = rep.no_downward_motion is not False
        checks: dict[str, Any] = {
            "rom_deg": float(rom_deg),
            "rom_passed": rom_passed,
            "start_lockout": None,
            "start_from_floor": True,
            "end_lockout": end_lockout,
            "shoulders_back_at_lockout": shoulders_back_ok,
            "no_hitching": no_hitching_ok,
            "no_downward_motion": no_downward_ok,
        }
        failures: list[str] = []
        if not rom_passed:
            failures.append(f"ROM below {spec.min_rom_deg} degrees")
        if not end_lockout:
            failures.append(f"finish {spec.primary_joint} angle not locked out")
        if not shoulders_back_ok:
            failures.append("shoulders not pulled back at lockout")
        if not no_hitching_ok:
            failures.append("hitching or thigh support detected")
        if not no_downward_ok:
            failures.append("downward bar motion detected before completion")
        return rom_passed, not failures, checks, failures

    rom_deg = abs(rep.start_primary_angle_deg - rep.bottom_primary_angle_deg)
    rom_passed = rom_deg >= spec.min_rom_deg
    start_lockout = rep.start_primary_angle_deg >= LOCKOUT_MIN_DEG
    end_lockout = rep.end_primary_angle_deg >= LOCKOUT_MIN_DEG

    checks = {
        "rom_deg": float(rom_deg),
        "rom_passed": rom_passed,
        "start_lockout": start_lockout,
        "end_lockout": end_lockout,
    }
    failures = []
    if not start_lockout:
        failures.append(f"start {spec.primary_joint} angle not locked out")
    if not rom_passed:
        failures.append(f"ROM below {spec.min_rom_deg} degrees")
    if not end_lockout:
        failures.append(f"finish {spec.primary_joint} angle not locked out")

    if exercise_slug == "muscle-up":
        transition_ok = rep.transition_completed is True
        swing_ok = rep.excessive_swing is not True
        checks["transition_completed"] = transition_ok
        checks["no_excessive_swing"] = swing_ok
        if not transition_ok:
            failures.append("muscle-up transition above bar/rings not confirmed")
        if not swing_ok:
            failures.append("excessive swing detected")
    elif exercise_slug == "pull-up-chin-up":
        chin_ok = rep.chin_over_bar is True
        hip_travel_ok = rep.hip_travel is not None and rep.hip_travel >= MIN_HIP_TRAVEL
        checks["chin_over_bar"] = chin_ok
        checks["hip_travel_sufficient"] = hip_travel_ok
        if not chin_ok:
            failures.append("chin did not clear top of bar")
        if not hip_travel_ok:
            failures.append(f"vertical hip travel below {MIN_HIP_TRAVEL}")
    elif exercise_slug == "dip":
        depth_ok = rep.shoulder_below_elbow is True
        hip_travel_ok = rep.hip_travel is not None and rep.hip_travel >= MIN_HIP_TRAVEL
        checks["shoulder_below_elbow"] = depth_ok
        checks["hip_travel_sufficient"] = hip_travel_ok
        if not depth_ok:
            failures.append("shoulder did not reach below elbow depth")
        if not hip_travel_ok:
            failures.append(f"vertical hip travel below {MIN_HIP_TRAVEL}")
    elif exercise_slug == "squat":
        depth_ok = rep.hip_below_knee is True
        no_downward_ok = rep.no_downward_motion is not False
        checks["hip_below_knee"] = depth_ok
        checks["no_downward_motion"] = no_downward_ok
        if not depth_ok:
            failures.append("hip crease did not descend below top of knee")
        if not no_downward_ok:
            failures.append("downward bar motion detected during ascent")
    elif exercise_slug == "bench-press":
        pause_ok = rep.chest_pause_detected is True
        contact_ok = rep.bench_contact_maintained is not False
        no_downward_ok = rep.no_downward_motion is not False
        checks["chest_pause_detected"] = pause_ok
        checks["bench_contact_maintained"] = contact_ok
        checks["no_downward_motion"] = no_downward_ok
        if not pause_ok:
            failures.append("motionless pause on chest not detected")
        if not contact_ok:
            failures.append("shoulder or glute contact with bench not maintained")
        if not no_downward_ok:
            failures.append("downward bar motion detected during press")

    return rom_passed, not failures, checks, failures


def evaluate_set_analysis(
    exercise_slug: str,
    reps: list[RepMeasurement],
    *,
    confidence: Decimal | None = None,
) -> EvaluationResult:
    """Evaluate measured rep data against FinalRep/IPF rules for an exercise."""
    if exercise_slug not in RULE_SPECS:
        raise ValueError(f"Unsupported exercise for analysis: {exercise_slug}")
    spec = RULE_SPECS[exercise_slug]

    if not reps:
        return _unavailable(
            "insufficient_frames",
            "No rep measurements were provided for analysis.",
            spec,
            confidence=confidence,
        )

    rep_confidences = [r.confidence for r in reps if r.confidence is not None]
    effective_confidence = (
        confidence
        if confidence is not None
        else (min(rep_confidences) if rep_confidences else None)
    )
    if effective_confidence is not None and effective_confidence < MIN_CONFIDENCE:
        return _unavailable(
            "low_confidence",
            f"Model confidence {effective_confidence} is below "
            f"threshold {MIN_CONFIDENCE}.",
            spec,
            confidence=effective_confidence,
        )

    missing_fields: set[str] = set()
    for rep in reps:
        if rep.start_primary_angle_deg is None:
            missing_fields.add(f"start {spec.primary_joint} angle")
        if rep.bottom_primary_angle_deg is None:
            missing_fields.add(f"bottom {spec.primary_joint} angle")
        if rep.end_primary_angle_deg is None:
            missing_fields.add(f"end {spec.primary_joint} angle")
        if rep.secondary_angle_deg is None:
            missing_fields.add(f"{spec.secondary_joint} angle")
        if spec.hip_travel_required and rep.hip_travel is None:
            missing_fields.add("hip_travel")

    if missing_fields:
        joined = ", ".join(sorted(missing_fields))
        return _unavailable(
            "missing_required_joints",
            f"Required joint measurements unavailable: {joined}.",
            spec,
            confidence=effective_confidence,
        )

    validated_count = 0
    rom_passed_count = 0
    per_rep_checks: list[dict[str, Any]] = []
    all_failures: list[str] = []

    for index, rep in enumerate(reps, start=1):
        rom_passed, valid, checks, failures = _evaluate_rep_rules(
            exercise_slug, rep, spec
        )
        if rom_passed:
            rom_passed_count += 1
        if valid:
            validated_count += 1
        else:
            all_failures.append(f"rep {index}: " + "; ".join(failures))
        per_rep_checks.append({"rep": index, "valid": valid, **checks})

    bottom_angles = [
        rep.bottom_primary_angle_deg
        for rep in reps
        if rep.bottom_primary_angle_deg is not None
    ]
    secondary_angles = [
        rep.secondary_angle_deg for rep in reps if rep.secondary_angle_deg is not None
    ]
    hip_travels = [rep.hip_travel for rep in reps if rep.hip_travel is not None]
    speeds = [rep.rep_speed_mps for rep in reps if rep.rep_speed_mps is not None]

    primary_angle = min(bottom_angles) if bottom_angles else None
    secondary_angle = (
        (sum(secondary_angles, Decimal(0)) / Decimal(len(secondary_angles))).quantize(
            Decimal("0.01")
        )
        if secondary_angles
        else None
    )
    hip_travel = max(hip_travels) if hip_travels else None
    rep_speed = (
        (sum(speeds, Decimal(0)) / Decimal(len(speeds))).quantize(Decimal("0.0001"))
        if speeds
        else None
    )

    feedback = (
        f"All {validated_count} rep(s) passed {spec.rulebook} standards."
        if not all_failures
        else f"{validated_count}/{len(reps)} rep(s) valid. " + " | ".join(all_failures)
    )

    return EvaluationResult(
        status=AnalysisStatus.available,
        include_in_progress=True,
        unavailable_reason=None,
        unavailable_message=None,
        validated_reps=validated_count,
        rom_passed_reps=rom_passed_count,
        primary_angle_deg=primary_angle,
        secondary_angle_deg=secondary_angle,
        hip_travel=hip_travel,
        rep_speed_mps=rep_speed,
        confidence=effective_confidence,
        rule_checks={
            "rulebook": spec.rulebook,
            "primary_joint": spec.primary_joint,
            "secondary_joint": spec.secondary_joint,
            "hip_travel_required": spec.hip_travel_required,
            "total_reps_evaluated": len(reps),
            "reps": per_rep_checks,
        },
        feedback=feedback,
    )
