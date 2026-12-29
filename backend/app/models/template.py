"""Read-only premade workout templates with ordered exercise entries."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class WorkoutTemplate(Base):
    """System-shipped premade template; never writable through the API."""

    __tablename__ = "workout_templates"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    exercises: Mapped[list["WorkoutTemplateExercise"]] = relationship(
        order_by="WorkoutTemplateExercise.position", back_populates="template"
    )


class WorkoutTemplateExercise(Base):
    """Ordered join row linking a template to one exercise, with optional defaults."""

    __tablename__ = "workout_template_exercises"

    template_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("workout_templates.id", ondelete="CASCADE"),
        primary_key=True,
    )
    exercise_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("exercises.id", ondelete="RESTRICT")
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    # A list of per-set target RPEs supports ascending effort prescriptions.
    default_sets: Mapped[int | None] = mapped_column(nullable=True)
    default_target_reps: Mapped[int | None] = mapped_column(nullable=True)
    default_target_rpes: Mapped[list[int] | None] = mapped_column(
        ARRAY(Integer), nullable=True
    )
    default_rest_seconds: Mapped[int | None] = mapped_column(nullable=True)

    template: Mapped[WorkoutTemplate] = relationship(back_populates="exercises")
