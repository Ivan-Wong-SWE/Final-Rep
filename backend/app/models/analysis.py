"""User-owned per-set movement analysis results."""

import enum
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AnalysisStatus(enum.Enum):
    """Per-set analysis classification used to include or exclude progress data."""

    available = "available"
    unavailable = "unavailable"
    manual = "manual"


class SetAnalysis(Base):
    """Saved FinalRep/IPF movement analysis attached to a single user-owned set."""

    __tablename__ = "set_analyses"
    __table_args__ = (
        ForeignKeyConstraint(
            ["set_id", "owner_id"],
            ["workout_sets.id", "workout_sets.owner_id"],
            ondelete="CASCADE",
            name="set_analyses_set_owner_fk",
        ),
        UniqueConstraint("set_id", name="set_analyses_set_id_unique"),
        CheckConstraint(
            "exercise_slug IN "
            "('muscle-up', 'pull-up-chin-up', 'dip', 'squat', 'bench-press', "
            "'deadlift')",
            name="set_analyses_exercise_slug_supported",
        ),
        CheckConstraint(
            "status != 'unavailable' OR "
            "(unavailable_reason IS NOT NULL AND unavailable_message IS NOT NULL)",
            name="set_analyses_unavailable_requires_reason",
        ),
        CheckConstraint(
            "status != 'unavailable' OR include_in_progress = false",
            name="set_analyses_unavailable_not_in_progress",
        ),
        CheckConstraint(
            "status != 'available' OR "
            "(unavailable_reason IS NULL AND unavailable_message IS NULL)",
            name="set_analyses_available_no_unavailable_msg",
        ),
        CheckConstraint(
            "status != 'manual' OR validated_reps IS NULL",
            name="set_analyses_manual_no_validated_reps",
        ),
        CheckConstraint(
            "status != 'unavailable' OR validated_reps IS NULL",
            name="set_analyses_unavailable_no_validated_reps",
        ),
        CheckConstraint(
            "validated_reps IS NULL OR validated_reps >= 0",
            name="set_analyses_validated_reps_nonnegative",
        ),
        CheckConstraint(
            "rom_passed_reps IS NULL OR rom_passed_reps >= 0",
            name="set_analyses_rom_passed_reps_nonnegative",
        ),
        CheckConstraint(
            "primary_angle_deg IS NULL OR "
            "(primary_angle_deg >= 0 AND primary_angle_deg <= 360)",
            name="set_analyses_primary_angle_range",
        ),
        CheckConstraint(
            "secondary_angle_deg IS NULL OR "
            "(secondary_angle_deg >= 0 AND secondary_angle_deg <= 360)",
            name="set_analyses_secondary_angle_range",
        ),
        CheckConstraint(
            "hip_travel IS NULL OR hip_travel >= 0",
            name="set_analyses_hip_travel_nonnegative",
        ),
        CheckConstraint(
            "rep_speed_mps IS NULL OR rep_speed_mps >= 0",
            name="set_analyses_rep_speed_nonnegative",
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="set_analyses_confidence_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    set_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    owner_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, index=True
    )
    exercise_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(
            AnalysisStatus,
            name="analysis_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    include_in_progress: Mapped[bool] = mapped_column(Boolean, nullable=False)
    unavailable_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unavailable_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    validated_reps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rom_passed_reps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    primary_angle_deg: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), nullable=True
    )
    secondary_angle_deg: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), nullable=True
    )
    hip_travel: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    rep_speed_mps: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    rule_checks: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
