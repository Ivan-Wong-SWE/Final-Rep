"""Exercise catalog model: system-seeded movements plus private custom exercises."""

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Enum, Index, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class LoadModel(enum.Enum):
    """Movement classification that drives the 1RM load model (Feature 7)."""

    calisthenics = "calisthenics"
    weights = "weights"


class Exercise(Base):
    """One exercise row: system-seeded (owner_id NULL) or a user's private custom."""

    __tablename__ = "exercises"
    __table_args__ = (
        # One custom exercise per (user, slug); NULL owner rows are exempt.
        UniqueConstraint("owner_id", "slug", name="exercises_user_slug_unique"),
        # Seeded slugs are globally unique and reserved against user-created names.
        Index(
            "exercises_system_slug_unique",
            "slug",
            unique=True,
            postgresql_where=text("owner_id IS NULL"),
        ),
        Index("exercises_owner_id", "owner_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(120))
    load_model: Mapped[LoadModel] = mapped_column(
        Enum(
            LoadModel,
            name="load_model",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        )
    )
    owner_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True, index=True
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
