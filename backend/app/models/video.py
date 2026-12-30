"""User-owned video metadata, storage quota anchors, and analysis attempts."""

import enum
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# PRD Feature 6 limits
GB_BYTES = 1_000_000_000
MAX_VIDEOS_PER_SOURCE = 10
MAX_DURATION_SECONDS = Decimal("120.00")
MAX_PROCESSING_SECONDS = 1800  # 30 minutes
DEFAULT_RESERVATION_TTL_SECONDS = 900  # 15 minutes
DEFAULT_LEASE_SECONDS = 300  # 5 minutes

DEDICATED_QUOTA_SLUGS: frozenset[str] = frozenset(
    {
        "muscle-up",
        "pull-up-chin-up",
        "dip",
        "squat",
    }
)
OTHER_QUOTA_BUCKET = "other"
ALL_QUOTA_BUCKETS: tuple[str, ...] = (
    "muscle-up",
    "pull-up-chin-up",
    "dip",
    "squat",
    OTHER_QUOTA_BUCKET,
)
QUOTA_BUCKET_BYTES = 2 * GB_BYTES
TOTAL_QUOTA_BYTES = 10 * GB_BYTES

ALLOWED_VIDEO_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "video/mp4",
        "video/webm",
        "video/quicktime",
    }
)

# Feature 8 enables deadlift pose analysis; deadlift videos share the "other" bucket.
VIDEO_EXCLUDED_SLUGS: frozenset[str] = frozenset()


def quota_bucket_for_exercise(exercise_slug: str) -> str:
    """Return the storage quota bucket name for an exercise slug."""
    if exercise_slug in DEDICATED_QUOTA_SLUGS:
        return exercise_slug
    return OTHER_QUOTA_BUCKET


class VideoSource(enum.Enum):
    """How a video was captured; live and upload have separate 10-item limits."""

    live = "live"
    upload = "upload"


class VideoUploadStatus(enum.Enum):
    """Lifecycle state for atomic quota reservation and reconciliation."""

    reserved = "reserved"
    stored = "stored"
    released = "released"
    deleted = "deleted"


class VideoSlotType(enum.Enum):
    """Comparison slot classification; PR and previous-session slots are unique."""

    regular = "regular"
    pr = "pr"
    previous_session = "previous_session"


class ProcessingStatus(enum.Enum):
    """Async video processing attempt state."""

    queued = "queued"
    processing = "processing"
    complete = "complete"
    failed = "failed"


class UserStorageQuota(Base):
    """Per-user lock row used to serialize atomic video quota checks."""

    __tablename__ = "user_storage_quotas"

    owner_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Video(Base):
    """User-owned video metadata with reservation and reconciliation accounting."""

    __tablename__ = "videos"
    __table_args__ = (
        ForeignKeyConstraint(
            ["set_id", "owner_id"],
            ["workout_sets.id", "workout_sets.owner_id"],
            ondelete="CASCADE",
            name="videos_set_owner_fk",
        ),
        UniqueConstraint("id", "owner_id", name="videos_id_owner_unique"),
        UniqueConstraint("object_key", name="videos_object_key_unique"),
        Index(
            "videos_one_active_comparison_slot",
            "owner_id",
            "exercise_slug",
            "slot_type",
            unique=True,
            postgresql_where=text(
                "slot_type IN ('pr', 'previous_session') "
                "AND upload_status IN ('reserved', 'stored')"
            ),
        ),
        Index(
            "videos_owner_source_status_idx",
            "owner_id",
            "source",
            "upload_status",
        ),
        CheckConstraint(
            "quota_bucket IN "
            "('muscle-up', 'pull-up-chin-up', 'dip', 'squat', 'other')",
            name="videos_quota_bucket_valid",
        ),
        CheckConstraint(
            "duration_seconds > 0 AND duration_seconds <= 120",
            name="videos_duration_limit",
        ),
        CheckConstraint("declared_bytes > 0", name="videos_declared_bytes_positive"),
        CheckConstraint("reserved_bytes >= 0", name="videos_reserved_bytes_nonneg"),
        CheckConstraint(
            "actual_bytes IS NULL OR actual_bytes >= 0",
            name="videos_actual_bytes_nonneg",
        ),
        CheckConstraint(
            "upload_status != 'reserved' OR "
            "(reserved_bytes = declared_bytes AND actual_bytes IS NULL)",
            name="videos_reserved_invariant",
        ),
        CheckConstraint(
            "upload_status != 'stored' OR "
            "(actual_bytes IS NOT NULL AND reserved_bytes = actual_bytes)",
            name="videos_stored_invariant",
        ),
        CheckConstraint(
            "upload_status NOT IN ('released', 'deleted') OR reserved_bytes = 0",
            name="videos_inactive_zero_reserved",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, index=True
    )
    set_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    exercise_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    quota_bucket: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[VideoSource] = mapped_column(
        Enum(
            VideoSource,
            name="video_source",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    slot_type: Mapped[VideoSlotType] = mapped_column(
        Enum(
            VideoSlotType,
            name="video_slot_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=VideoSlotType.regular,
    )
    upload_status: Mapped[VideoUploadStatus] = mapped_column(
        Enum(
            VideoUploadStatus,
            name="video_upload_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=VideoUploadStatus.reserved,
    )
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    duration_seconds: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    declared_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reserved_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reservation_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    replaced_by_video_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class VideoAnalysisAttempt(Base):
    """Queued/processing attempt record with atomic single-active-attempt guarantee."""

    __tablename__ = "video_analysis_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["video_id", "owner_id"],
            ["videos.id", "videos.owner_id"],
            ondelete="CASCADE",
            name="video_attempts_video_owner_fk",
        ),
        ForeignKeyConstraint(
            ["set_id", "owner_id"],
            ["workout_sets.id", "workout_sets.owner_id"],
            ondelete="CASCADE",
            name="video_attempts_set_owner_fk",
        ),
        UniqueConstraint(
            "video_id",
            "attempt_number",
            name="video_attempts_video_number_unique",
        ),
        Index(
            "video_analysis_attempts_one_active_per_video",
            "video_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'processing')"),
        ),
        CheckConstraint("attempt_number > 0", name="video_attempts_number_positive"),
        CheckConstraint(
            "status != 'failed' OR "
            "(failure_reason IS NOT NULL AND failure_message IS NOT NULL)",
            name="video_attempts_failed_requires_reason",
        ),
        CheckConstraint(
            "status != 'complete' OR "
            "(completed_at IS NOT NULL AND failure_reason IS NULL "
            "AND failure_message IS NULL)",
            name="video_attempts_complete_invariant",
        ),
        CheckConstraint(
            "status != 'processing' OR "
            "(started_at IS NOT NULL AND lease_owner IS NOT NULL "
            "AND lease_expires_at IS NOT NULL)",
            name="video_attempts_processing_requires_lease",
        ),
        CheckConstraint(
            "status != 'queued' OR "
            "(lease_owner IS NULL AND lease_expires_at IS NULL)",
            name="video_attempts_queued_no_lease",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    video_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, index=True
    )
    owner_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, index=True
    )
    set_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[ProcessingStatus] = mapped_column(
        Enum(
            ProcessingStatus,
            name="processing_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=ProcessingStatus.queued,
    )
    failure_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    timeout_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
