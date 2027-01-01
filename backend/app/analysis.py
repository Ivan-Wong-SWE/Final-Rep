"""Authenticated per-set movement analysis endpoints."""

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.routing import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import security
from app.analysis_rules import (
    SUPPORTED_ANALYSIS_SLUGS,
    RepMeasurement,
    evaluate_set_analysis,
)
from app.db import get_user_session
from app.models.analysis import AnalysisStatus, SetAnalysis
from app.models.exercise import Exercise
from app.models.workout import WorkoutSession, WorkoutSet
from app.types import (
    AnalysisView,
    EvaluateAnalysisRequest,
    JointPixelMeasurement,
    PatchAnalysis,
    UpsertAnalysis,
)

analysis_router = APIRouter()


def user_session(
    user_id: Annotated[str, Depends(security.current_user_id)],
) -> Generator[Session, None, None]:
    """Yield a database session with transaction-local RLS identity."""
    yield from get_user_session(user_id)


def _parse_uuid(raw_id: str) -> UUID:
    try:
        return UUID(raw_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")


def _to_view(row: SetAnalysis) -> AnalysisView:
    return AnalysisView(
        id=row.id,
        set_id=row.set_id,
        exercise_slug=row.exercise_slug,
        status=row.status.value,
        include_in_progress=row.include_in_progress,
        unavailable_reason=row.unavailable_reason,
        unavailable_message=row.unavailable_message,
        validated_reps=row.validated_reps,
        rom_passed_reps=row.rom_passed_reps,
        primary_angle_deg=row.primary_angle_deg,
        secondary_angle_deg=row.secondary_angle_deg,
        hip_travel=row.hip_travel,
        rep_speed_mps=row.rep_speed_mps,
        confidence=row.confidence,
        rule_checks=row.rule_checks,
        feedback=row.feedback,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _fetch_owned_workout(
    workout_id: UUID, user_id: str, session: Session
) -> WorkoutSession:
    row = session.execute(
        select(WorkoutSession).where(
            WorkoutSession.id == workout_id,
            WorkoutSession.owner_id == UUID(user_id),
        )
    ).scalar_one_or_none()
    if row is None or str(row.owner_id) != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return row


def _fetch_owned_set(
    workout_id: UUID, set_id: UUID, user_id: str, session: Session
) -> WorkoutSet:
    row = session.execute(
        select(WorkoutSet).where(
            WorkoutSet.id == set_id,
            WorkoutSet.workout_id == workout_id,
            WorkoutSet.owner_id == UUID(user_id),
        )
    ).scalar_one_or_none()
    if row is None or str(row.owner_id) != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return row


def _fetch_supported_exercise(
    exercise_id: UUID, user_id: str, session: Session
) -> Exercise:
    exercise = session.execute(
        select(Exercise).where(
            Exercise.id == exercise_id,
            (Exercise.owner_id.is_(None) | (Exercise.owner_id == UUID(user_id))),
        )
    ).scalar_one_or_none()
    if exercise is None:
        raise HTTPException(status_code=404, detail="Not found")
    if exercise.slug not in SUPPORTED_ANALYSIS_SLUGS:
        supported = ", ".join(sorted(SUPPORTED_ANALYSIS_SLUGS))
        raise HTTPException(
            status_code=422,
            detail=f"Analysis is only supported for: {supported}",
        )
    return exercise


def _fetch_owned_analysis(
    set_id: UUID, user_id: str, session: Session
) -> SetAnalysis | None:
    row = session.execute(
        select(SetAnalysis).where(
            SetAnalysis.set_id == set_id,
            SetAnalysis.owner_id == UUID(user_id),
        )
    ).scalar_one_or_none()
    if row is not None and str(row.owner_id) != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return row


@analysis_router.get(
    "/workouts/{workout_id}/analyses", response_model=list[AnalysisView]
)
def list_workout_analyses(
    workout_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> list[AnalysisView]:
    """List saved analyses for all sets in the caller's workout."""
    workout_uuid = _parse_uuid(workout_id)
    _fetch_owned_workout(workout_uuid, user_id, session)
    rows = (
        session.execute(
            select(SetAnalysis)
            .join(WorkoutSet, WorkoutSet.id == SetAnalysis.set_id)
            .where(
                WorkoutSet.workout_id == workout_uuid,
                WorkoutSet.owner_id == UUID(user_id),
                SetAnalysis.owner_id == UUID(user_id),
            )
            .order_by(WorkoutSet.position)
        )
        .scalars()
        .all()
    )
    return [_to_view(row) for row in rows]


@analysis_router.get(
    "/workouts/{workout_id}/sets/{set_id}/analysis", response_model=AnalysisView
)
def get_set_analysis(
    workout_id: str,
    set_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> AnalysisView:
    """Fetch saved analysis for a single set owned by the caller."""
    workout_uuid = _parse_uuid(workout_id)
    set_uuid = _parse_uuid(set_id)
    _fetch_owned_set(workout_uuid, set_uuid, user_id, session)
    row = _fetch_owned_analysis(set_uuid, user_id, session)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return _to_view(row)


@analysis_router.put(
    "/workouts/{workout_id}/sets/{set_id}/analysis", response_model=AnalysisView
)
def upsert_set_analysis(
    workout_id: str,
    set_id: str,
    payload: UpsertAnalysis,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> AnalysisView:
    """Create or replace saved analysis for a supported exercise set."""
    workout_uuid = _parse_uuid(workout_id)
    set_uuid = _parse_uuid(set_id)
    workout_set = _fetch_owned_set(workout_uuid, set_uuid, user_id, session)
    exercise = _fetch_supported_exercise(workout_set.exercise_id, user_id, session)
    row = _fetch_owned_analysis(set_uuid, user_id, session)
    now = datetime.now(UTC)
    include_flag = bool(payload.include_in_progress)
    if row is None:
        row = SetAnalysis(
            id=uuid4(),
            set_id=workout_set.id,
            owner_id=UUID(user_id),
            exercise_slug=exercise.slug,
            status=payload.status,
            include_in_progress=include_flag,
            unavailable_reason=payload.unavailable_reason,
            unavailable_message=payload.unavailable_message,
            validated_reps=payload.validated_reps,
            rom_passed_reps=payload.rom_passed_reps,
            primary_angle_deg=payload.primary_angle_deg,
            secondary_angle_deg=payload.secondary_angle_deg,
            hip_travel=payload.hip_travel,
            rep_speed_mps=payload.rep_speed_mps,
            confidence=payload.confidence,
            rule_checks=payload.rule_checks,
            feedback=payload.feedback,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        row.exercise_slug = exercise.slug
        row.status = payload.status
        row.include_in_progress = include_flag
        row.unavailable_reason = payload.unavailable_reason
        row.unavailable_message = payload.unavailable_message
        row.validated_reps = payload.validated_reps
        row.rom_passed_reps = payload.rom_passed_reps
        row.primary_angle_deg = payload.primary_angle_deg
        row.secondary_angle_deg = payload.secondary_angle_deg
        row.hip_travel = payload.hip_travel
        row.rep_speed_mps = payload.rep_speed_mps
        row.confidence = payload.confidence
        row.rule_checks = payload.rule_checks
        row.feedback = payload.feedback
        row.updated_at = now
    session.flush()
    return _to_view(row)


@analysis_router.patch(
    "/workouts/{workout_id}/sets/{set_id}/analysis", response_model=AnalysisView
)
def update_set_analysis(
    workout_id: str,
    set_id: str,
    payload: PatchAnalysis,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> AnalysisView:
    """Partially update an existing analysis (e.g., progress inclusion toggle)."""
    workout_uuid = _parse_uuid(workout_id)
    set_uuid = _parse_uuid(set_id)
    _fetch_owned_set(workout_uuid, set_uuid, user_id, session)
    row = _fetch_owned_analysis(set_uuid, user_id, session)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")

    fields = payload.model_fields_set
    if "include_in_progress" in fields:
        if row.status == AnalysisStatus.unavailable and payload.include_in_progress:
            raise HTTPException(
                status_code=422,
                detail="unavailable analysis cannot be included in progress",
            )
        if payload.include_in_progress is not None:
            row.include_in_progress = payload.include_in_progress
    if "unavailable_reason" in fields:
        if (
            row.status == AnalysisStatus.available
            and payload.unavailable_reason is not None
        ):
            raise HTTPException(
                status_code=422,
                detail="available analysis cannot set unavailable_reason",
            )
        if row.status == AnalysisStatus.unavailable and not payload.unavailable_reason:
            raise HTTPException(
                status_code=422,
                detail="unavailable analysis requires unavailable_reason",
            )
        row.unavailable_reason = payload.unavailable_reason
    if "unavailable_message" in fields:
        if (
            row.status == AnalysisStatus.available
            and payload.unavailable_message is not None
        ):
            raise HTTPException(
                status_code=422,
                detail="available analysis cannot set unavailable_message",
            )
        if row.status == AnalysisStatus.unavailable and not payload.unavailable_message:
            raise HTTPException(
                status_code=422,
                detail="unavailable analysis requires unavailable_message",
            )
        row.unavailable_message = payload.unavailable_message
    for attr in (
        "rom_passed_reps",
        "primary_angle_deg",
        "secondary_angle_deg",
        "hip_travel",
        "rep_speed_mps",
        "feedback",
    ):
        if attr in fields:
            setattr(row, attr, getattr(payload, attr))

    row.updated_at = datetime.now(UTC)
    session.flush()
    return _to_view(row)


@analysis_router.delete(
    "/workouts/{workout_id}/sets/{set_id}/analysis", status_code=204
)
def delete_set_analysis(
    workout_id: str,
    set_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> None:
    """Delete saved analysis while preserving the workout session and set."""
    workout_uuid = _parse_uuid(workout_id)
    set_uuid = _parse_uuid(set_id)
    _fetch_owned_set(workout_uuid, set_uuid, user_id, session)
    row = _fetch_owned_analysis(set_uuid, user_id, session)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    session.delete(row)
    session.flush()


@analysis_router.post(
    "/workouts/{workout_id}/sets/{set_id}/analysis/evaluate",
    response_model=AnalysisView,
)
def evaluate_and_save_analysis(
    workout_id: str,
    set_id: str,
    payload: EvaluateAnalysisRequest,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> AnalysisView:
    """Evaluate measurements against FinalRep/IPF rules and persist the result."""
    workout_uuid = _parse_uuid(workout_id)
    set_uuid = _parse_uuid(set_id)
    workout_set = _fetch_owned_set(workout_uuid, set_uuid, user_id, session)
    exercise = _fetch_supported_exercise(workout_set.exercise_id, user_id, session)

    measurements = [
        RepMeasurement(
            **rep.model_dump(exclude={"joint_pixel_paths"}),
            joint_pixel_paths={
                joint: JointPixelMeasurement(**path.model_dump())
                for joint, path in rep.joint_pixel_paths.items()
            },
        )
        for rep in payload.reps
    ]
    result = evaluate_set_analysis(
        exercise.slug,
        measurements,
        confidence=payload.confidence,
        user_height_cm=payload.user_height_cm,
        require_velocity=True,
    )

    row = _fetch_owned_analysis(set_uuid, user_id, session)
    now = datetime.now(UTC)
    if row is None:
        row = SetAnalysis(
            id=uuid4(),
            set_id=workout_set.id,
            owner_id=UUID(user_id),
            exercise_slug=exercise.slug,
            status=result.status,
            include_in_progress=result.include_in_progress,
            unavailable_reason=result.unavailable_reason,
            unavailable_message=result.unavailable_message,
            validated_reps=result.validated_reps,
            rom_passed_reps=result.rom_passed_reps,
            primary_angle_deg=result.primary_angle_deg,
            secondary_angle_deg=result.secondary_angle_deg,
            hip_travel=result.hip_travel,
            rep_speed_mps=result.rep_speed_mps,
            confidence=result.confidence,
            rule_checks=result.rule_checks,
            feedback=result.feedback,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        row.exercise_slug = exercise.slug
        row.status = result.status
        row.include_in_progress = result.include_in_progress
        row.unavailable_reason = result.unavailable_reason
        row.unavailable_message = result.unavailable_message
        row.validated_reps = result.validated_reps
        row.rom_passed_reps = result.rom_passed_reps
        row.primary_angle_deg = result.primary_angle_deg
        row.secondary_angle_deg = result.secondary_angle_deg
        row.hip_travel = result.hip_travel
        row.rep_speed_mps = result.rep_speed_mps
        row.confidence = result.confidence
        row.rule_checks = result.rule_checks
        row.feedback = result.feedback
        row.updated_at = now
    session.flush()
    return _to_view(row)
