"""Feature 3: exercise catalog, private custom exercises, read-only templates."""

from collections import defaultdict
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Annotated, cast
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.routing import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.db import get_user_session
from app.models.exercise import Exercise, LoadModel
from app.models.template import WorkoutTemplate, WorkoutTemplateExercise

catalog_router = APIRouter()


def user_session(
    user_id: Annotated[str, Depends(security.current_user_id)],
) -> Generator[Session, None, None]:
    """RLS-scoped session for the authenticated user; fails closed on setup errors."""
    yield from get_user_session(user_id)


def slugify(name: str) -> str:
    """Normalized uniqueness key: lowercase alphanumeric segments joined by hyphens."""
    normalized = "".join(char.lower() if char.isalnum() else "-" for char in name)
    return "-".join(part for part in normalized.split("-") if part)[:120]


class ExerciseView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    load_model: str
    is_system: bool


class TemplateExerciseView(BaseModel):
    id: UUID
    name: str
    position: int
    default_sets: int | None = None
    default_target_reps: int | None = None
    default_target_rpes: list[int] | None = None
    default_rest_seconds: int | None = None


class TemplateView(BaseModel):
    id: UUID
    name: str
    description: str | None = None
    exercises: list[TemplateExerciseView]


class CreateExercise(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    load_model: str = Field(pattern="^(calisthenics|weights)$")

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class UpdateExercise(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    load_model: str | None = Field(default=None, pattern="^(calisthenics|weights)$")

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value

    @model_validator(mode="after")
    def at_least_one_field(self) -> "UpdateExercise":
        if self.name is None and self.load_model is None:
            raise ValueError("at least one of name or load_model must be provided")
        return self


def exercise_view(row: Exercise) -> ExerciseView:
    return ExerciseView(
        id=row.id,
        name=row.name,
        slug=row.slug,
        load_model=row.load_model.value,
        is_system=row.owner_id is None,
    )


def fetch_owned_exercise(exercise_id: str, user_id: str, session: Session) -> Exercise:
    """Resolve an exercise; 404 for malformed, missing, system, or other-user ids."""
    try:
        exercise_uuid = UUID(exercise_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")
    row = session.execute(
        select(Exercise).where(
            Exercise.id == exercise_uuid, Exercise.archived_at.is_(None)
        )
    ).scalar_one_or_none()
    # RLS hides other users' rows; this ownership check is defense in depth.
    if (
        row is None
        or row.owner_id is None
        or str(row.owner_id) != user_id
        or row.archived_at is not None
    ):
        raise HTTPException(status_code=404, detail="Not found")
    return row


@catalog_router.get("/exercises", response_model=list[ExerciseView])
def list_exercises(
    session: Annotated[Session, Depends(user_session)],
) -> list[ExerciseView]:
    """Seeded exercises plus the caller's own custom exercises (RLS-filtered)."""
    rows = (
        session.execute(
            select(Exercise)
            .where(Exercise.archived_at.is_(None))
            .order_by(Exercise.slug)
        )
        .scalars()
        .all()
    )
    return [exercise_view(row) for row in rows]


@catalog_router.post("/exercises", response_model=ExerciseView, status_code=201)
def create_exercise(
    payload: CreateExercise,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> ExerciseView:
    """Create a private custom exercise owned by the authenticated user."""
    slug = slugify(payload.name)
    clash = session.execute(
        select(Exercise).where(Exercise.slug == slug)
    ).scalar_one_or_none()
    if clash is not None:
        raise HTTPException(status_code=409, detail="Exercise name already exists")
    exercise = Exercise(
        id=uuid4(),
        name=payload.name,
        slug=slug,
        load_model=LoadModel(payload.load_model),
        owner_id=UUID(user_id),
    )
    session.add(exercise)
    try:
        session.flush()
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Exercise name already exists")
    return exercise_view(exercise)


@catalog_router.patch("/exercises/{exercise_id}", response_model=ExerciseView)
def update_exercise(
    exercise_id: str,
    payload: UpdateExercise,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> ExerciseView:
    """Rename or reclassify the caller's own custom exercise."""
    row = fetch_owned_exercise(exercise_id, user_id, session)
    if payload.name is not None:
        new_slug = slugify(payload.name)
        if new_slug != row.slug:
            clash = session.execute(
                select(Exercise).where(Exercise.slug == new_slug, Exercise.id != row.id)
            ).scalar_one_or_none()
            if clash is not None:
                raise HTTPException(
                    status_code=409, detail="Exercise name already exists"
                )
        row.name = payload.name
        row.slug = new_slug
    if payload.load_model is not None:
        row.load_model = LoadModel(payload.load_model)
    try:
        session.flush()
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Exercise name already exists")
    return exercise_view(row)


@catalog_router.delete("/exercises/{exercise_id}", status_code=204)
def delete_exercise(
    exercise_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> None:
    """Archive the caller's custom exercise; system seeds are never changeable."""
    row = fetch_owned_exercise(exercise_id, user_id, session)
    row.archived_at = datetime.now(UTC)
    session.flush()


def exercise_entry_view(
    template_exercise: WorkoutTemplateExercise,
    exercise: Exercise,
) -> TemplateExerciseView:
    return TemplateExerciseView(
        id=exercise.id,
        name=exercise.name,
        position=template_exercise.position,
        default_sets=template_exercise.default_sets,
        default_target_reps=template_exercise.default_target_reps,
        default_target_rpes=template_exercise.default_target_rpes,
        default_rest_seconds=template_exercise.default_rest_seconds,
    )


@catalog_router.get("/templates", response_model=list[TemplateView])
def list_templates(
    _session: Annotated[Session, Depends(user_session)],
) -> list[TemplateView]:
    """All premade templates with their ordered exercise entries."""
    templates = session_execute_templates(_session)
    entries = session_execute_entries(_session)
    grouped: dict[UUID, list[TemplateExerciseView]] = defaultdict(list)
    for template_exercise, exercise in entries:
        grouped[template_exercise.template_id].append(
            exercise_entry_view(template_exercise, exercise)
        )
    return [
        TemplateView(
            id=template.id,
            name=template.name,
            description=template.description,
            exercises=grouped.get(template.id, []),
        )
        for template in templates
    ]


@catalog_router.get("/templates/{template_id}", response_model=TemplateView)
def get_template(
    template_id: str,
    _session: Annotated[Session, Depends(user_session)],
) -> TemplateView:
    """Fetch one premade template; 404 for malformed or unknown ids."""
    try:
        template_uuid = UUID(template_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")
    session = _session
    template = session.execute(
        select(WorkoutTemplate).where(WorkoutTemplate.id == template_uuid)
    ).scalar_one_or_none()
    if template is None:
        raise HTTPException(status_code=404, detail="Not found")
    entries = cast(
        list[tuple[WorkoutTemplateExercise, Exercise]],
        session.execute(
            select(WorkoutTemplateExercise, Exercise)
            .join(
                Exercise,
                Exercise.id == WorkoutTemplateExercise.exercise_id,
            )
            .where(WorkoutTemplateExercise.template_id == template_uuid)
            .order_by(WorkoutTemplateExercise.position)
        ).all(),
    )
    return TemplateView(
        id=template.id,
        name=template.name,
        description=template.description,
        exercises=[exercise_entry_view(te, e) for te, e in entries],
    )


def session_execute_templates(session: Session) -> list[WorkoutTemplate]:
    return list(
        session.execute(select(WorkoutTemplate).order_by(WorkoutTemplate.name))
        .scalars()
        .all()
    )


def session_execute_entries(
    session: Session,
) -> list[tuple[WorkoutTemplateExercise, Exercise]]:
    return cast(
        list[tuple[WorkoutTemplateExercise, Exercise]],
        list(
            session.execute(
                select(WorkoutTemplateExercise, Exercise)
                .join(
                    Exercise,
                    Exercise.id == WorkoutTemplateExercise.exercise_id,
                )
                .order_by(WorkoutTemplateExercise.position)
            ).all()
        ),
    )
