"""Exercise catalog, private custom exercises, and premade/custom templates."""

from collections import defaultdict
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Annotated, cast
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.routing import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import delete, select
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
    is_custom: bool = False
    source_template_id: UUID | None = None
    exercises: list[TemplateExerciseView]


class TemplateExerciseInput(BaseModel):
    exercise_id: UUID
    default_sets: int | None = Field(default=None, gt=0)
    default_target_reps: int | None = Field(default=None, gt=0)
    default_target_rpes: list[int] | None = None
    default_rest_seconds: int | None = Field(default=None, ge=0)

    @field_validator("default_target_rpes")
    @classmethod
    def validate_rpes(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("default_target_rpes must not be empty")
        if any(rpe < 1 or rpe > 10 for rpe in value):
            raise ValueError("default_target_rpes entries must be between 1 and 10")
        return value


class CreateTemplate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    exercises: list[TemplateExerciseInput] = Field(min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class CopyTemplate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class UpdateTemplate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    exercises: list[TemplateExerciseInput] | None = Field(
        default=None, min_length=1, max_length=50
    )

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def require_any_field(self) -> "UpdateTemplate":
        if not self.model_fields_set:
            raise ValueError(
                "at least one of name, description, or exercises must be provided"
            )
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name must not be null")
        if "exercises" in self.model_fields_set and self.exercises is None:
            raise ValueError("exercises must not be null")
        return self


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


def template_view(
    template: WorkoutTemplate,
    entries: list[tuple[WorkoutTemplateExercise, Exercise]],
) -> TemplateView:
    return TemplateView(
        id=template.id,
        name=template.name,
        description=template.description,
        is_custom=template.owner_id is not None,
        source_template_id=template.source_template_id,
        exercises=[exercise_entry_view(te, e) for te, e in entries],
    )


def fetch_visible_template(
    template_id: str, user_id: str, session: Session
) -> WorkoutTemplate:
    """Resolve an active system or caller-owned template; 404 otherwise."""
    try:
        template_uuid = UUID(template_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")
    row = session.execute(
        select(WorkoutTemplate).where(
            WorkoutTemplate.id == template_uuid,
            WorkoutTemplate.archived_at.is_(None),
        )
    ).scalar_one_or_none()
    if (
        row is None
        or row.archived_at is not None
        or (row.owner_id is not None and str(row.owner_id) != user_id)
    ):
        raise HTTPException(status_code=404, detail="Not found")
    return row


def fetch_owned_template(
    template_id: str, user_id: str, session: Session
) -> WorkoutTemplate:
    """Resolve a caller-owned active template; 404 for system or other-user ids."""
    row = fetch_visible_template(template_id, user_id, session)
    if row.owner_id is None or str(row.owner_id) != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return row


def fetch_template_entries(
    template_id: UUID, session: Session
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
                .where(WorkoutTemplateExercise.template_id == template_id)
                .order_by(WorkoutTemplateExercise.position)
            ).all()
        ),
    )


def resolve_template_exercises(
    items: list[TemplateExerciseInput],
    user_id: str,
    session: Session,
) -> dict[UUID, Exercise]:
    """Ensure every exercise referenced by a custom template is visible and active."""
    requested_ids = {item.exercise_id for item in items}
    rows = (
        session.execute(
            select(Exercise).where(
                Exercise.id.in_(requested_ids),
                Exercise.archived_at.is_(None),
                (Exercise.owner_id.is_(None) | (Exercise.owner_id == UUID(user_id))),
            )
        )
        .scalars()
        .all()
    )
    resolved = {
        row.id: row
        for row in rows
        if row.archived_at is None
        and (row.owner_id is None or str(row.owner_id) == user_id)
    }
    if len(resolved) != len(requested_ids):
        raise HTTPException(status_code=404, detail="Exercise not found")
    return resolved


@catalog_router.get("/templates", response_model=list[TemplateView])
def list_templates(
    _session: Annotated[Session, Depends(user_session)],
) -> list[TemplateView]:
    """All active premade and caller-owned custom templates (RLS-filtered)."""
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
            is_custom=template.owner_id is not None,
            source_template_id=template.source_template_id,
            exercises=grouped.get(template.id, []),
        )
        for template in templates
    ]


@catalog_router.get("/templates/{template_id}", response_model=TemplateView)
def get_template(
    template_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    _session: Annotated[Session, Depends(user_session)],
) -> TemplateView:
    """Fetch one active premade or caller-owned custom template."""
    template = fetch_visible_template(template_id, user_id, _session)
    entries = fetch_template_entries(template.id, _session)
    return template_view(template, entries)


@catalog_router.post("/templates", response_model=TemplateView, status_code=201)
def create_template(
    payload: CreateTemplate,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> TemplateView:
    """Create a private custom workout template owned by the authenticated user."""
    exercises_by_id = resolve_template_exercises(payload.exercises, user_id, session)
    template = WorkoutTemplate(
        id=uuid4(),
        name=payload.name,
        description=payload.description,
        owner_id=UUID(user_id),
        source_template_id=None,
    )
    session.add(template)
    session.flush()
    created_entries: list[tuple[WorkoutTemplateExercise, Exercise]] = []
    for position, item in enumerate(payload.exercises, start=1):
        entry = WorkoutTemplateExercise(
            template_id=template.id,
            exercise_id=item.exercise_id,
            position=position,
            default_sets=item.default_sets,
            default_target_reps=item.default_target_reps,
            default_target_rpes=item.default_target_rpes,
            default_rest_seconds=item.default_rest_seconds,
        )
        session.add(entry)
        created_entries.append((entry, exercises_by_id[item.exercise_id]))
    session.flush()
    return template_view(template, created_entries)


@catalog_router.post(
    "/templates/{template_id}/copy", response_model=TemplateView, status_code=201
)
def copy_template(
    template_id: str,
    payload: CopyTemplate,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> TemplateView:
    """Copy a visible premade or custom template into a private custom template."""
    source = fetch_visible_template(template_id, user_id, session)
    source_entries = fetch_template_entries(source.id, session)
    copy_name = (
        payload.name if payload.name is not None else f"{source.name} (Copy)"[:120]
    )
    copy_description = (
        payload.description
        if "description" in payload.model_fields_set
        else source.description
    )
    copied = WorkoutTemplate(
        id=uuid4(),
        name=copy_name,
        description=copy_description,
        owner_id=UUID(user_id),
        source_template_id=source.id,
    )
    session.add(copied)
    session.flush()
    copied_entries: list[tuple[WorkoutTemplateExercise, Exercise]] = []
    for position, (source_entry, exercise) in enumerate(source_entries, start=1):
        entry = WorkoutTemplateExercise(
            template_id=copied.id,
            exercise_id=source_entry.exercise_id,
            position=position,
            default_sets=source_entry.default_sets,
            default_target_reps=source_entry.default_target_reps,
            default_target_rpes=(
                list(source_entry.default_target_rpes)
                if source_entry.default_target_rpes is not None
                else None
            ),
            default_rest_seconds=source_entry.default_rest_seconds,
        )
        session.add(entry)
        copied_entries.append((entry, exercise))
    session.flush()
    return template_view(copied, copied_entries)


@catalog_router.patch("/templates/{template_id}", response_model=TemplateView)
def update_template(
    template_id: str,
    payload: UpdateTemplate,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> TemplateView:
    """Update a caller's private custom template; system templates are immutable."""
    template = fetch_owned_template(template_id, user_id, session)
    if "name" in payload.model_fields_set and payload.name is not None:
        template.name = payload.name
    if "description" in payload.model_fields_set:
        template.description = payload.description
    entries: list[tuple[WorkoutTemplateExercise, Exercise]]
    if "exercises" in payload.model_fields_set and payload.exercises is not None:
        exercises_by_id = resolve_template_exercises(
            payload.exercises, user_id, session
        )
        session.execute(
            delete(WorkoutTemplateExercise).where(
                WorkoutTemplateExercise.template_id == template.id
            )
        )
        session.flush()
        entries = []
        for position, item in enumerate(payload.exercises, start=1):
            entry = WorkoutTemplateExercise(
                template_id=template.id,
                exercise_id=item.exercise_id,
                position=position,
                default_sets=item.default_sets,
                default_target_reps=item.default_target_reps,
                default_target_rpes=item.default_target_rpes,
                default_rest_seconds=item.default_rest_seconds,
            )
            session.add(entry)
            entries.append((entry, exercises_by_id[item.exercise_id]))
    else:
        entries = fetch_template_entries(template.id, session)
    template.updated_at = datetime.now(UTC)
    session.flush()
    return template_view(template, entries)


@catalog_router.delete("/templates/{template_id}", status_code=204)
def delete_template(
    template_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> None:
    """Archive a caller's custom template; system templates are never changeable."""
    template = fetch_owned_template(template_id, user_id, session)
    template.archived_at = datetime.now(UTC)
    session.flush()


def session_execute_templates(session: Session) -> list[WorkoutTemplate]:
    return list(
        session.execute(
            select(WorkoutTemplate)
            .where(WorkoutTemplate.archived_at.is_(None))
            .order_by(WorkoutTemplate.name)
        )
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
                    WorkoutTemplate,
                    WorkoutTemplate.id == WorkoutTemplateExercise.template_id,
                )
                .join(
                    Exercise,
                    Exercise.id == WorkoutTemplateExercise.exercise_id,
                )
                .where(WorkoutTemplate.archived_at.is_(None))
                .order_by(WorkoutTemplateExercise.position)
            ).all()
        ),
    )
