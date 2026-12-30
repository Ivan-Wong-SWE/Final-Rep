"""Atomic quota accounting, reservation reclamation, and attempt lease logic.

All functions execute inside a caller-supplied SQLAlchemy Session scoped with
transaction-local PostgreSQL RLS context (`app.user_id`). No worker identity or
RLS bypass is implemented here because worker identity remains an open PRD
decision requiring owner approval.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.video import (
    ALL_QUOTA_BUCKETS,
    DEFAULT_LEASE_SECONDS,
    MAX_PROCESSING_SECONDS,
    MAX_VIDEOS_PER_SOURCE,
    QUOTA_BUCKET_BYTES,
    TOTAL_QUOTA_BYTES,
    ProcessingStatus,
    UserStorageQuota,
    Video,
    VideoAnalysisAttempt,
    VideoSource,
    VideoUploadStatus,
)
from app.video_storage import (
    ObjectStorage,
    StorageObjectNotFoundError,
    StorageUnavailableError,
)


@dataclass(frozen=True)
class BucketUsage:
    bucket: str
    used_bytes: int
    reserved_bytes: int
    limit_bytes: int


@dataclass(frozen=True)
class QuotaUsage:
    total_used_bytes: int
    total_reserved_bytes: int
    total_limit_bytes: int
    buckets: dict[str, BucketUsage]
    live_count: int
    live_limit: int
    upload_count: int
    upload_limit: int


def ensure_quota_lock(session: Session, owner_id: UUID) -> UserStorageQuota:
    """Acquire a transaction-scoped row lock serializing a user's quota changes."""
    session.execute(
        pg_insert(UserStorageQuota)
        .values(owner_id=owner_id)
        .on_conflict_do_nothing(index_elements=[UserStorageQuota.owner_id])
    )
    row = session.execute(
        select(UserStorageQuota)
        .where(UserStorageQuota.owner_id == owner_id)
        .with_for_update()
    ).scalar_one()
    return row


def compute_quota_usage(session: Session, owner_id: UUID) -> QuotaUsage:
    """Compute active used/reserved bytes and live/upload item counts for a user."""
    rows = (
        session.execute(
            select(Video).where(
                Video.owner_id == owner_id,
                Video.upload_status.in_(
                    (VideoUploadStatus.reserved, VideoUploadStatus.stored)
                ),
            )
        )
        .scalars()
        .all()
    )

    used_by_bucket = {bucket: 0 for bucket in ALL_QUOTA_BUCKETS}
    reserved_by_bucket = {bucket: 0 for bucket in ALL_QUOTA_BUCKETS}
    live_count = 0
    upload_count = 0

    for video in rows:
        if video.source == VideoSource.live:
            live_count += 1
        else:
            upload_count += 1
        if video.upload_status == VideoUploadStatus.stored:
            used_by_bucket[video.quota_bucket] += int(video.actual_bytes or 0)
        else:
            reserved_by_bucket[video.quota_bucket] += int(video.reserved_bytes)

    buckets = {
        bucket: BucketUsage(
            bucket=bucket,
            used_bytes=used_by_bucket[bucket],
            reserved_bytes=reserved_by_bucket[bucket],
            limit_bytes=QUOTA_BUCKET_BYTES,
        )
        for bucket in ALL_QUOTA_BUCKETS
    }
    return QuotaUsage(
        total_used_bytes=sum(used_by_bucket.values()),
        total_reserved_bytes=sum(reserved_by_bucket.values()),
        total_limit_bytes=TOTAL_QUOTA_BYTES,
        buckets=buckets,
        live_count=live_count,
        live_limit=MAX_VIDEOS_PER_SOURCE,
        upload_count=upload_count,
        upload_limit=MAX_VIDEOS_PER_SOURCE,
    )


def fits_within_quota(
    usage: QuotaUsage,
    *,
    bucket: str,
    additional_bytes: int,
    freed_bucket_bytes: int = 0,
    freed_total_bytes: int = 0,
) -> bool:
    """Check whether additional_bytes fits in both the lift bucket and 10 GB total."""
    if additional_bytes < 0:
        return True
    bucket_usage = usage.buckets[bucket]
    current_bucket = (
        bucket_usage.used_bytes + bucket_usage.reserved_bytes - freed_bucket_bytes
    )
    current_total = (
        usage.total_used_bytes + usage.total_reserved_bytes - freed_total_bytes
    )
    return (
        current_bucket + additional_bytes <= bucket_usage.limit_bytes
        and current_total + additional_bytes <= usage.total_limit_bytes
    )


def reclaim_expired_reservations(
    session: Session,
    owner_id: UUID,
    storage: ObjectStorage,
    *,
    now: datetime | None = None,
) -> tuple[int, int]:
    """Release expired unfinalized reservations and best-effort delete orphan blobs."""
    current = now or datetime.now(UTC)
    expired = (
        session.execute(
            select(Video)
            .where(
                Video.owner_id == owner_id,
                Video.upload_status == VideoUploadStatus.reserved,
                Video.reservation_expires_at.is_not(None),
                Video.reservation_expires_at <= current,
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )

    reclaimed_count = 0
    reclaimed_bytes = 0
    for video in expired:
        if storage.is_configured:
            try:
                storage.delete(video.object_key)
            except (StorageObjectNotFoundError, StorageUnavailableError):
                pass
        reclaimed_bytes += int(video.reserved_bytes)
        video.upload_status = VideoUploadStatus.released
        video.reserved_bytes = 0
        video.reservation_expires_at = None
        video.updated_at = current
        reclaimed_count += 1
    if expired:
        session.flush()
    return reclaimed_count, reclaimed_bytes


def timeout_expired_attempts(
    session: Session,
    *,
    owner_id: UUID,
    now: datetime | None = None,
    video_id: UUID | None = None,
) -> list[UUID]:
    """Fail queued/processing attempts past the 30-minute maximum; keep the video."""
    current = now or datetime.now(UTC)
    stmt = select(VideoAnalysisAttempt).where(
        VideoAnalysisAttempt.owner_id == owner_id,
        VideoAnalysisAttempt.status.in_(
            (ProcessingStatus.queued, ProcessingStatus.processing)
        ),
        VideoAnalysisAttempt.timeout_at <= current,
    )
    if video_id is not None:
        stmt = stmt.where(VideoAnalysisAttempt.video_id == video_id)
    rows = session.execute(stmt.with_for_update()).scalars().all()
    timed_out_ids: list[UUID] = []
    for attempt in rows:
        attempt.status = ProcessingStatus.failed
        attempt.failure_reason = "timeout"
        attempt.failure_message = (
            "Analysis exceeded the 30-minute maximum processing time. "
            "Your workout and video have been retained."
        )
        attempt.lease_expires_at = None
        attempt.completed_at = current
        attempt.updated_at = current
        timed_out_ids.append(attempt.id)
    if timed_out_ids:
        session.flush()
    return timed_out_ids


def next_attempt_number(session: Session, video_id: UUID, owner_id: UUID) -> int:
    """Return the next sequential attempt number for a video."""
    current_max = session.execute(
        select(func.max(VideoAnalysisAttempt.attempt_number)).where(
            VideoAnalysisAttempt.video_id == video_id,
            VideoAnalysisAttempt.owner_id == owner_id,
        )
    ).scalar_one_or_none()
    return int(current_max or 0) + 1


def claim_attempt(
    session: Session,
    *,
    attempt_id: UUID,
    owner_id: UUID,
    lease_owner: str,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    now: datetime | None = None,
) -> VideoAnalysisAttempt | None:
    """Atomically claim a queued attempt or recover an expired lease before timeout."""
    if not lease_owner.strip() or lease_seconds <= 0:
        raise ValueError("lease_owner must be non-empty and lease_seconds positive")
    current = now or datetime.now(UTC)
    attempt = session.execute(
        select(VideoAnalysisAttempt)
        .where(
            VideoAnalysisAttempt.id == attempt_id,
            VideoAnalysisAttempt.owner_id == owner_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if attempt is None:
        return None

    if (
        attempt.status in (ProcessingStatus.queued, ProcessingStatus.processing)
        and attempt.timeout_at <= current
    ):
        attempt.status = ProcessingStatus.failed
        attempt.failure_reason = "timeout"
        attempt.failure_message = (
            "Analysis exceeded the 30-minute maximum processing time. "
            "Your workout and video have been retained."
        )
        attempt.lease_expires_at = None
        attempt.completed_at = current
        attempt.updated_at = current
        session.flush()
        return None

    if attempt.status == ProcessingStatus.queued:
        attempt.status = ProcessingStatus.processing
        attempt.started_at = current
        attempt.timeout_at = min(
            attempt.timeout_at,
            current + timedelta(seconds=MAX_PROCESSING_SECONDS),
        )
        attempt.lease_owner = lease_owner
        attempt.lease_expires_at = current + timedelta(seconds=lease_seconds)
        attempt.updated_at = current
        session.flush()
        return attempt

    if (
        attempt.status == ProcessingStatus.processing
        and attempt.lease_expires_at is not None
        and attempt.lease_expires_at <= current
    ):
        attempt.lease_owner = lease_owner
        attempt.lease_expires_at = current + timedelta(seconds=lease_seconds)
        attempt.updated_at = current
        session.flush()
        return attempt

    return None


def heartbeat_attempt(
    session: Session,
    *,
    attempt_id: UUID,
    owner_id: UUID,
    lease_owner: str,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    now: datetime | None = None,
) -> VideoAnalysisAttempt | None:
    """Extend an active attempt lease only for the current lease owner."""
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    current = now or datetime.now(UTC)
    attempt = session.execute(
        select(VideoAnalysisAttempt)
        .where(
            VideoAnalysisAttempt.id == attempt_id,
            VideoAnalysisAttempt.owner_id == owner_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        attempt is None
        or attempt.status != ProcessingStatus.processing
        or attempt.lease_owner != lease_owner
        or attempt.timeout_at <= current
    ):
        return None
    attempt.lease_expires_at = current + timedelta(seconds=lease_seconds)
    attempt.updated_at = current
    session.flush()
    return attempt


def complete_attempt(
    session: Session,
    *,
    attempt_id: UUID,
    owner_id: UUID,
    lease_owner: str,
    now: datetime | None = None,
) -> VideoAnalysisAttempt | None:
    """Mark a processing attempt complete if caller still holds the valid lease."""
    current = now or datetime.now(UTC)
    attempt = session.execute(
        select(VideoAnalysisAttempt)
        .where(
            VideoAnalysisAttempt.id == attempt_id,
            VideoAnalysisAttempt.owner_id == owner_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        attempt is None
        or attempt.status != ProcessingStatus.processing
        or attempt.lease_owner != lease_owner
    ):
        return None
    if attempt.timeout_at <= current:
        attempt.status = ProcessingStatus.failed
        attempt.failure_reason = "timeout"
        attempt.failure_message = (
            "Analysis exceeded the 30-minute maximum processing time. "
            "Your workout and video have been retained."
        )
        attempt.lease_expires_at = None
        attempt.completed_at = current
        attempt.updated_at = current
        session.flush()
        return None
    attempt.status = ProcessingStatus.complete
    attempt.failure_reason = None
    attempt.failure_message = None
    attempt.lease_expires_at = None
    attempt.completed_at = current
    attempt.updated_at = current
    session.flush()
    return attempt


def fail_attempt(
    session: Session,
    *,
    attempt_id: UUID,
    owner_id: UUID,
    lease_owner: str,
    reason: str,
    message: str,
    now: datetime | None = None,
) -> VideoAnalysisAttempt | None:
    """Mark a processing attempt failed if caller still holds the valid lease."""
    clean_reason = reason.strip()
    clean_message = message.strip()
    if not clean_reason or not clean_message:
        raise ValueError("reason and message are required")
    current = now or datetime.now(UTC)
    attempt = session.execute(
        select(VideoAnalysisAttempt)
        .where(
            VideoAnalysisAttempt.id == attempt_id,
            VideoAnalysisAttempt.owner_id == owner_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        attempt is None
        or attempt.status != ProcessingStatus.processing
        or attempt.lease_owner != lease_owner
    ):
        return None
    attempt.status = ProcessingStatus.failed
    attempt.failure_reason = clean_reason[:64]
    attempt.failure_message = clean_message
    attempt.lease_expires_at = None
    attempt.completed_at = current
    attempt.updated_at = current
    session.flush()
    return attempt
