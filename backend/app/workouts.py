"""Authenticated workout session, set logging, and history endpoints."""

from collections.abc import Generator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, cast
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Query
from fastapi.routing import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import security
from app.db import get_user_session
from app.models.exercise import Exercise
from app.models.template import WorkoutTemplate
from app.models.workout import WorkoutSession, WorkoutSet

workout_router = APIRouter()


def user_session(
    user_id: Annotated[str, Depends(security.current_user_id)],
) -> Generator[Session, None, None]:
    """Yield a database session with transaction-local RLS identity."""
    yield from get_user_session(user_id)


class SetView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exercise_id: UUID
    exercise_name: str
    position: int
    reps: int
    weight: Decimal
    rpe: Decimal


class WorkoutView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    template_id: UUID | None
    started_at: datetime
    finished_at: datetime | None
    sets: list[SetView]


class CreateWorkout(BaseModel):
    template_id: UUID | None = None


class CreateSet(BaseModel):
    exercise_id: UUID
    reps: int = Field(gt=0)
    weight: Decimal = Field(default=Decimal(0), ge=0, max_digits=8, decimal_places=2)
    rpe: Decimal = Field(ge=1, le=10, max_digits=3, decimal_places=1)


def parse_workout_id(workout_id: str) -> UUID:
    try:
        return UUID(workout_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")


def fetch_workout(workout_id: UUID, user_id: str, session: Session) -> WorkoutSession:
    row = session.execute(
        select(WorkoutSession)
        .options(selectinload(WorkoutSession.sets))
        .where(
            WorkoutSession.id == workout_id, WorkoutSession.owner_id == UUID(user_id)
        )
    ).scalar_one_or_none()
    if row is None or str(row.owner_id) != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return row


@workout_router.post("/workouts", response_model=WorkoutView, status_code=201)
def create_workout(
    payload: CreateWorkout,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> WorkoutView:
    if payload.template_id is not None:
        template = session.execute(
            select(WorkoutTemplate).where(
                WorkoutTemplate.id == payload.template_id,
                WorkoutTemplate.archived_at.is_(None),
                (
                    WorkoutTemplate.owner_id.is_(None)
                    | (WorkoutTemplate.owner_id == UUID(user_id))
                ),
            )
        ).scalar_one_or_none()
        if template is None:
            raise HTTPException(status_code=404, detail="Not found")
    workout = WorkoutSession(
        id=uuid4(),
        owner_id=UUID(user_id),
        template_id=payload.template_id,
        started_at=datetime.now(UTC),
    )
    session.add(workout)
    session.flush()
    return WorkoutView.model_validate(workout)


@workout_router.get("/workouts", response_model=list[WorkoutView])
def list_workouts(
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[WorkoutView]:
    rows = (
        session.execute(
            select(WorkoutSession)
            .options(selectinload(WorkoutSession.sets))
            .where(WorkoutSession.owner_id == UUID(user_id))
            .order_by(WorkoutSession.started_at.desc(), WorkoutSession.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return [WorkoutView.model_validate(row) for row in rows]


@workout_router.get("/workouts/{workout_id}", response_model=WorkoutView)
def get_workout(
    workout_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> WorkoutView:
    return WorkoutView.model_validate(
        fetch_workout(parse_workout_id(workout_id), user_id, session)
    )


@workout_router.post(
    "/workouts/{workout_id}/sets", response_model=SetView, status_code=201
)
def log_set(
    workout_id: str,
    payload: CreateSet,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> SetView:
    workout = fetch_workout(parse_workout_id(workout_id), user_id, session)
    if workout.finished_at is not None:
        raise HTTPException(status_code=409, detail="Workout is already finished")
    exercise = session.execute(
        select(Exercise).where(
            Exercise.id == payload.exercise_id,
            Exercise.archived_at.is_(None),
            (Exercise.owner_id.is_(None) | (Exercise.owner_id == UUID(user_id))),
        )
    ).scalar_one_or_none()
    if exercise is None:
        raise HTTPException(status_code=404, detail="Not found")
    next_position = session.execute(
        select(func.coalesce(func.max(WorkoutSet.position), 0) + 1).where(
            WorkoutSet.workout_id == workout.id,
            WorkoutSet.owner_id == UUID(user_id),
        )
    ).scalar_one()
    row = WorkoutSet(
        id=uuid4(),
        workout_id=workout.id,
        owner_id=UUID(user_id),
        exercise_id=exercise.id,
        exercise_name=exercise.name,
        position=cast(int, next_position),
        reps=payload.reps,
        weight=payload.weight,
        rpe=payload.rpe,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Could not add set to workout")
    return SetView.model_validate(row)


@workout_router.post("/workouts/{workout_id}/finish", response_model=WorkoutView)
def finish_workout(
    workout_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> WorkoutView:
    workout = fetch_workout(parse_workout_id(workout_id), user_id, session)
    if workout.finished_at is None:
        workout.finished_at = datetime.now(UTC)
        session.flush()
    return WorkoutView.model_validate(workout)
