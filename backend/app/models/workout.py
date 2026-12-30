"""User-owned workout sessions and logged sets."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class WorkoutSession(Base):
    """One workout performed by a single authenticated user."""

    __tablename__ = "workout_sessions"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="workout_sessions_id_owner_unique"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, index=True
    )
    template_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("workout_templates.id", ondelete="RESTRICT"),
        nullable=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sets: Mapped[list["WorkoutSet"]] = relationship(
        back_populates="workout",
        cascade="all, delete-orphan",
        order_by="WorkoutSet.position",
    )


class WorkoutSet(Base):
    """A completed exercise set recorded in a workout session."""

    __tablename__ = "workout_sets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workout_id", "owner_id"],
            ["workout_sessions.id", "workout_sessions.owner_id"],
            ondelete="CASCADE",
            name="workout_sets_workout_owner_fk",
        ),
        UniqueConstraint("id", "owner_id", name="workout_sets_id_owner_unique"),
        UniqueConstraint(
            "workout_id", "position", name="workout_sets_workout_position_unique"
        ),
        CheckConstraint("position > 0", name="workout_sets_position_positive"),
        CheckConstraint("reps > 0", name="workout_sets_reps_positive"),
        CheckConstraint("weight >= 0", name="workout_sets_weight_nonnegative"),
        CheckConstraint("rpe >= 1 AND rpe <= 10", name="workout_sets_rpe_range"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    workout_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    owner_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, index=True
    )
    exercise_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("exercises.id", ondelete="RESTRICT"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    reps: Mapped[int] = mapped_column(Integer, nullable=False)
    weight: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal(0)
    )
    rpe: Mapped[Decimal] = mapped_column(Numeric(3, 1), nullable=False)
    exercise_name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    workout: Mapped[WorkoutSession] = relationship(back_populates="sets")
