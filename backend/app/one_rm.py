"""Authenticated 1RM estimation endpoints (PRD Feature 7)."""

from collections import Counter
from collections.abc import Generator
from datetime import datetime
from decimal import Decimal
from typing import Annotated, cast
from uuid import UUID

from fastapi import Depends, HTTPException, Query
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app import security
from app.db import get_user_session
from app.models.analysis import AnalysisStatus, SetAnalysis
from app.models.exercise import Exercise, LoadModel
from app.models.workout import WorkoutSession, WorkoutSet
from app.one_rm_formulas import (
    MAX_BODYWEIGHT,
    MAX_EPLEY_REPS,
    MIN_EPLEY_REPS,
    OneRmResult,
    calculate_one_rm,
    evaluate_set_inclusion,
    resolve_one_rm_spec,
)

one_rm_router = APIRouter()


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


def _validate_optional_bodyweight(bodyweight: Decimal | None) -> Decimal | None:
    if bodyweight is None:
        return None
    if (
        not bodyweight.is_finite()
        or bodyweight <= Decimal(0)
        or bodyweight > MAX_BODYWEIGHT
    ):
        raise HTTPException(
            status_code=422,
            detail=f"bodyweight must be a finite number > 0 and <= {MAX_BODYWEIGHT}",
        )
    return bodyweight


class EstimateOneRmRequest(BaseModel):
    exercise_id: UUID | None = None
    load_model: LoadModel | None = None
    reps: int = Field(ge=MIN_EPLEY_REPS, le=MAX_EPLEY_REPS)
    weight: Decimal = Field(ge=0, max_digits=8, decimal_places=2)
    bodyweight: Decimal | None = Field(
        default=None, gt=0, le=MAX_BODYWEIGHT, max_digits=6, decimal_places=2
    )

    @model_validator(mode="after")
    def require_exercise_or_load_model(self) -> "EstimateOneRmRequest":
        if self.exercise_id is None and self.load_model is None:
            raise ValueError("at least one of exercise_id or load_model is required")
        return self


class OneRmEstimateView(BaseModel):
    exercise_id: UUID | None
    exercise_slug: str | None
    load_model: str
    formula: str
    divisor: Decimal
    reps: int
    external_weight: Decimal
    bodyweight: Decimal | None
    total_load: Decimal
    estimated_1rm: Decimal
    estimated_total_1rm: Decimal


class SetOneRmView(BaseModel):
    set_id: UUID
    workout_id: UUID
    started_at: datetime
    position: int
    rpe: Decimal
    analysis_status: str | None
    include_in_progress: bool | None
    reps: int
    external_weight: Decimal
    bodyweight: Decimal | None
    total_load: Decimal
    estimated_1rm: Decimal
    estimated_total_1rm: Decimal


class ExerciseOneRmResponse(BaseModel):
    exercise_id: UUID
    exercise_name: str
    exercise_slug: str
    load_model: str
    formula: str
    divisor: Decimal
    bodyweight: Decimal | None
    include_manual: bool
    best_estimate: SetOneRmView | None
    estimates: list[SetOneRmView]
    excluded_count: int
    excluded_by_reason: dict[str, int]


class SetOneRmDetailResponse(BaseModel):
    set_id: UUID
    workout_id: UUID
    exercise_id: UUID
    exercise_slug: str
    included: bool
    excluded_reason: str | None
    analysis_status: str | None
    include_in_progress: bool | None
    estimate: OneRmEstimateView | None


def _to_estimate_view(
    result: OneRmResult,
    *,
    exercise_id: UUID | None,
    exercise_slug: str | None,
) -> OneRmEstimateView:
    return OneRmEstimateView(
        exercise_id=exercise_id,
        exercise_slug=exercise_slug,
        load_model=result.load_model.value,
        formula=result.formula.value,
        divisor=result.divisor,
        reps=result.reps,
        external_weight=result.external_weight,
        bodyweight=result.bodyweight,
        total_load=result.total_load,
        estimated_1rm=result.estimated_1rm,
        estimated_total_1rm=result.estimated_total_1rm,
    )


def _fetch_accessible_exercise(
    exercise_id: UUID,
    user_id: str,
    session: Session,
    *,
    allow_archived: bool = False,
) -> Exercise:
    owner_uuid = UUID(user_id)
    conditions = [
        Exercise.id == exercise_id,
        (Exercise.owner_id.is_(None) | (Exercise.owner_id == owner_uuid)),
    ]
    if not allow_archived:
        conditions.append(Exercise.archived_at.is_(None))
    row = session.execute(select(Exercise).where(*conditions)).scalar_one_or_none()
    if row is None or (row.owner_id is not None and str(row.owner_id) != user_id):
        raise HTTPException(status_code=404, detail="Not found")
    return row


def _fetch_owned_set_with_session(
    workout_id: UUID,
    set_id: UUID,
    user_id: str,
    session: Session,
) -> WorkoutSet:
    owner_uuid = UUID(user_id)
    row = session.execute(
        select(WorkoutSet)
        .join(WorkoutSession, WorkoutSession.id == WorkoutSet.workout_id)
        .where(
            WorkoutSet.id == set_id,
            WorkoutSet.workout_id == workout_id,
            WorkoutSet.owner_id == owner_uuid,
            WorkoutSession.owner_id == owner_uuid,
        )
    ).scalar_one_or_none()
    if row is None or str(row.owner_id) != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return row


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


@one_rm_router.post("/1rm/estimate", response_model=OneRmEstimateView)
def estimate_one_rm(
    payload: EstimateOneRmRequest,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> OneRmEstimateView:
    """Calculate a stateless 1RM estimate for an exercise or explicit load model."""
    exercise_id: UUID | None = None
    exercise_slug: str | None = None
    if payload.exercise_id is not None:
        exercise = _fetch_accessible_exercise(payload.exercise_id, user_id, session)
        exercise_id = exercise.id
        exercise_slug = exercise.slug
        load_model = exercise.load_model
    else:
        assert payload.load_model is not None
        load_model = payload.load_model

    spec = resolve_one_rm_spec(exercise_slug, load_model)
    try:
        result = calculate_one_rm(
            reps=payload.reps,
            external_weight=payload.weight,
            spec=spec,
            bodyweight=payload.bodyweight,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    return _to_estimate_view(
        result, exercise_id=exercise_id, exercise_slug=exercise_slug
    )


@one_rm_router.get("/exercises/{exercise_id}/1rm", response_model=ExerciseOneRmResponse)
def get_exercise_one_rm(
    exercise_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    bodyweight: Annotated[Decimal | None, Query(gt=0, le=MAX_BODYWEIGHT)] = None,
    include_manual: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ExerciseOneRmResponse:
    """Compute best and historical 1RM estimates across the caller's logged sets."""
    exercise_uuid = _parse_uuid(exercise_id)
    validated_bw = _validate_optional_bodyweight(bodyweight)
    exercise = _fetch_accessible_exercise(exercise_uuid, user_id, session)
    spec = resolve_one_rm_spec(exercise.slug, exercise.load_model)

    if spec.load_model == LoadModel.calisthenics and validated_bw is None:
        raise HTTPException(
            status_code=422,
            detail="bodyweight is required for calisthenics 1RM estimates",
        )

    owner_uuid = UUID(user_id)
    rows = cast(
        list[tuple[WorkoutSet, datetime, SetAnalysis | None]],
        session.execute(
            select(WorkoutSet, WorkoutSession.started_at, SetAnalysis)
            .join(WorkoutSession, WorkoutSession.id == WorkoutSet.workout_id)
            .outerjoin(
                SetAnalysis,
                and_(
                    SetAnalysis.set_id == WorkoutSet.id,
                    SetAnalysis.owner_id == owner_uuid,
                ),
            )
            .where(
                WorkoutSet.exercise_id == exercise.id,
                WorkoutSet.owner_id == owner_uuid,
                WorkoutSession.owner_id == owner_uuid,
            )
            .order_by(
                WorkoutSession.started_at.desc(),
                WorkoutSet.position.desc(),
                WorkoutSet.id.desc(),
            )
        ).all(),
    )

    estimates: list[SetOneRmView] = []
    best_estimate: SetOneRmView | None = None
    excluded_reasons: Counter[str] = Counter()

    for set_row, started_at, analysis in rows:
        if str(set_row.owner_id) != user_id:
            raise HTTPException(status_code=404, detail="Not found")
        if analysis is not None and str(analysis.owner_id) != user_id:
            raise HTTPException(status_code=404, detail="Not found")

        status: AnalysisStatus | None = analysis.status if analysis else None
        include_flag: bool | None = analysis.include_in_progress if analysis else None
        decision = evaluate_set_inclusion(
            status, include_flag, include_manual=include_manual
        )
        if not decision.included:
            excluded_reasons[decision.reason or "excluded"] += 1
            continue

        try:
            result = calculate_one_rm(
                reps=set_row.reps,
                external_weight=set_row.weight,
                spec=spec,
                bodyweight=validated_bw,
            )
        except ValueError:
            excluded_reasons["invalid_input"] += 1
            continue

        item = SetOneRmView(
            set_id=set_row.id,
            workout_id=set_row.workout_id,
            started_at=started_at,
            position=set_row.position,
            rpe=set_row.rpe,
            analysis_status=status.value if status is not None else None,
            include_in_progress=include_flag,
            reps=result.reps,
            external_weight=result.external_weight,
            bodyweight=result.bodyweight,
            total_load=result.total_load,
            estimated_1rm=result.estimated_1rm,
            estimated_total_1rm=result.estimated_total_1rm,
        )
        if best_estimate is None or item.estimated_1rm > best_estimate.estimated_1rm:
            best_estimate = item
        if len(estimates) < limit:
            estimates.append(item)

    excluded_by_reason = dict(sorted(excluded_reasons.items()))
    return ExerciseOneRmResponse(
        exercise_id=exercise.id,
        exercise_name=exercise.name,
        exercise_slug=exercise.slug,
        load_model=spec.load_model.value,
        formula=spec.formula.value,
        divisor=spec.divisor,
        bodyweight=(
            validated_bw if spec.load_model == LoadModel.calisthenics else None
        ),
        include_manual=include_manual,
        best_estimate=best_estimate,
        estimates=estimates,
        excluded_count=sum(excluded_reasons.values()),
        excluded_by_reason=excluded_by_reason,
    )


@one_rm_router.get(
    "/workouts/{workout_id}/sets/{set_id}/1rm",
    response_model=SetOneRmDetailResponse,
)
def get_set_one_rm(
    workout_id: str,
    set_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    bodyweight: Annotated[Decimal | None, Query(gt=0, le=MAX_BODYWEIGHT)] = None,
    include_manual: Annotated[bool, Query()] = True,
) -> SetOneRmDetailResponse:
    """Compute the 1RM estimate for one caller-owned workout set."""
    workout_uuid = _parse_uuid(workout_id)
    set_uuid = _parse_uuid(set_id)
    validated_bw = _validate_optional_bodyweight(bodyweight)
    workout_set = _fetch_owned_set_with_session(
        workout_uuid, set_uuid, user_id, session
    )
    exercise = _fetch_accessible_exercise(
        workout_set.exercise_id, user_id, session, allow_archived=True
    )
    spec = resolve_one_rm_spec(exercise.slug, exercise.load_model)

    if spec.load_model == LoadModel.calisthenics and validated_bw is None:
        raise HTTPException(
            status_code=422,
            detail="bodyweight is required for calisthenics 1RM estimates",
        )

    analysis = _fetch_owned_analysis(workout_set.id, user_id, session)
    status: AnalysisStatus | None = analysis.status if analysis else None
    include_flag: bool | None = analysis.include_in_progress if analysis else None
    decision = evaluate_set_inclusion(
        status, include_flag, include_manual=include_manual
    )
    if not decision.included:
        return SetOneRmDetailResponse(
            set_id=workout_set.id,
            workout_id=workout_set.workout_id,
            exercise_id=exercise.id,
            exercise_slug=exercise.slug,
            included=False,
            excluded_reason=decision.reason,
            analysis_status=status.value if status is not None else None,
            include_in_progress=include_flag,
            estimate=None,
        )

    try:
        result = calculate_one_rm(
            reps=workout_set.reps,
            external_weight=workout_set.weight,
            spec=spec,
            bodyweight=validated_bw,
        )
    except ValueError:
        return SetOneRmDetailResponse(
            set_id=workout_set.id,
            workout_id=workout_set.workout_id,
            exercise_id=exercise.id,
            exercise_slug=exercise.slug,
            included=False,
            excluded_reason="invalid_input",
            analysis_status=status.value if status is not None else None,
            include_in_progress=include_flag,
            estimate=None,
        )

    return SetOneRmDetailResponse(
        set_id=workout_set.id,
        workout_id=workout_set.workout_id,
        exercise_id=exercise.id,
        exercise_slug=exercise.slug,
        included=True,
        excluded_reason=None,
        analysis_status=status.value if status is not None else None,
        include_in_progress=include_flag,
        estimate=_to_estimate_view(
            result, exercise_id=exercise.id, exercise_slug=exercise.slug
        ),
    )
