"""System premade and user-owned custom workout templates."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class WorkoutTemplate(Base):
    """System-shipped premade template (owner_id NULL) or user custom program."""

    __tablename__ = "workout_templates"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="workout_templates_id_owner_unique"),
        Index("workout_templates_owner_id", "owner_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    owner_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    source_template_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("workout_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    exercises: Mapped[list["WorkoutTemplateExercise"]] = relationship(
        order_by="WorkoutTemplateExercise.position", back_populates="template"
    )


class WorkoutTemplateExercise(Base):
    """Ordered join row linking a template to one exercise, with optional defaults."""

    __tablename__ = "workout_template_exercises"
    __table_args__ = (
        CheckConstraint("position > 0", name="wte_position_positive"),
        CheckConstraint(
            "default_sets IS NULL OR default_sets > 0",
            name="wte_default_sets_positive",
        ),
        CheckConstraint(
            "default_target_reps IS NULL OR default_target_reps > 0",
            name="wte_default_target_reps_positive",
        ),
        CheckConstraint(
            "default_rest_seconds IS NULL OR default_rest_seconds >= 0",
            name="wte_default_rest_nonnegative",
        ),
    )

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
