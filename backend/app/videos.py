"""Authenticated video reservation, quota, slot, delete, and retry endpoints."""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.routing import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.analysis_rules import SUPPORTED_ANALYSIS_SLUGS
from app.db import get_user_session
from app.models.analysis import AnalysisStatus, SetAnalysis
from app.models.exercise import Exercise
from app.models.video import (
    ALLOWED_VIDEO_CONTENT_TYPES,
    DEFAULT_RESERVATION_TTL_SECONDS,
    MAX_DURATION_SECONDS,
    MAX_PROCESSING_SECONDS,
    VIDEO_EXCLUDED_SLUGS,
    ProcessingStatus,
    Video,
    VideoAnalysisAttempt,
    VideoSlotType,
    VideoSource,
    VideoUploadStatus,
    quota_bucket_for_exercise,
)
from app.models.workout import WorkoutSet
from app.video_processing import (
    compute_quota_usage,
    ensure_quota_lock,
    fits_within_quota,
    next_attempt_number,
    reclaim_expired_reservations,
    timeout_expired_attempts,
)
from app.video_storage import (
    ObjectStorage,
    ProcessingQueue,
    QueueEnqueueError,
    StorageError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
    UnconfiguredObjectStorage,
    UnconfiguredProcessingQueue,
    UploadTarget,
)

video_router = APIRouter()

_DEFAULT_STORAGE = UnconfiguredObjectStorage()
_DEFAULT_QUEUE = UnconfiguredProcessingQueue()


def user_session(
    user_id: Annotated[str, Depends(security.current_user_id)],
) -> Generator[Session, None, None]:
    """Yield a database session with transaction-local RLS identity."""
    yield from get_user_session(user_id)


def get_object_storage() -> ObjectStorage:
    """Return the configured object storage adapter (fail-closed by default)."""
    return _DEFAULT_STORAGE


def get_processing_queue() -> ProcessingQueue:
    """Return the configured durable processing queue adapter."""
    return _DEFAULT_QUEUE


def _parse_uuid(raw_id: str) -> UUID:
    try:
        return UUID(raw_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


# --- Response and Request Schemas ---


class BucketQuotaView(BaseModel):
    bucket: str
    used_bytes: int
    reserved_bytes: int
    limit_bytes: int


class QuotaView(BaseModel):
    total_used_bytes: int
    total_reserved_bytes: int
    total_limit_bytes: int
    buckets: list[BucketQuotaView]
    live_count: int
    live_limit: int
    upload_count: int
    upload_limit: int


class AttemptView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    set_id: UUID
    attempt_number: int
    status: str
    failure_reason: str | None
    failure_message: str | None
    queued_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    timeout_at: datetime
    created_at: datetime
    updated_at: datetime


class UploadTargetView(BaseModel):
    object_key: str
    upload_url: str
    method: str
    expires_in_seconds: int


class VideoView(BaseModel):
    id: UUID
    set_id: UUID
    exercise_slug: str
    quota_bucket: str
    source: str
    slot_type: str
    upload_status: str
    object_key: str
    content_type: str
    duration_seconds: Decimal
    declared_bytes: int
    reserved_bytes: int
    actual_bytes: int | None
    reservation_expires_at: datetime | None
    replaced_by_video_id: UUID | None
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    latest_attempt: AttemptView | None = None


class ReserveVideoResponse(BaseModel):
    video: VideoView
    replaced_video_id: UUID | None = None
    upload_target: UploadTargetView | None = None


class ReclaimResponse(BaseModel):
    reclaimed_count: int
    reclaimed_bytes: int


class ReserveVideoRequest(BaseModel):
    set_id: UUID
    source: VideoSource
    content_type: str = Field(max_length=100)
    duration_seconds: Decimal = Field(
        gt=0,
        le=MAX_DURATION_SECONDS,
        max_digits=6,
        decimal_places=2,
    )
    declared_bytes: int = Field(gt=0)
    slot_type: VideoSlotType = VideoSlotType.regular
    replace_oldest: bool = True

    @field_validator("content_type")
    @classmethod
    def validate_content_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_VIDEO_CONTENT_TYPES:
            allowed = ", ".join(sorted(ALLOWED_VIDEO_CONTENT_TYPES))
            raise ValueError(f"Unsupported video content_type; allowed: {allowed}")
        return normalized


class UpdateSlotRequest(BaseModel):
    slot_type: VideoSlotType


class ManualAnalysisFromVideoRequest(BaseModel):
    include_in_progress: bool = True
    rom_passed_reps: int | None = Field(default=None, ge=0)
    primary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    secondary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    hip_travel: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=4
    )
    rep_speed_mps: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=4
    )
    feedback: str | None = Field(default=None, max_length=2000)

    @field_validator("feedback")
    @classmethod
    def normalize_feedback(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class ManualAnalysisView(BaseModel):
    id: UUID
    set_id: UUID
    video_id: UUID
    exercise_slug: str
    status: str
    include_in_progress: bool
    validated_reps: int | None
    rom_passed_reps: int | None
    primary_angle_deg: Decimal | None
    secondary_angle_deg: Decimal | None
    hip_travel: Decimal | None
    rep_speed_mps: Decimal | None
    feedback: str | None
    created_at: datetime
    updated_at: datetime


# --- Helpers ---


def _attempt_to_view(attempt: VideoAnalysisAttempt) -> AttemptView:
    return AttemptView(
        id=attempt.id,
        video_id=attempt.video_id,
        set_id=attempt.set_id,
        attempt_number=attempt.attempt_number,
        status=attempt.status.value,
        failure_reason=attempt.failure_reason,
        failure_message=attempt.failure_message,
        queued_at=attempt.queued_at,
        started_at=attempt.started_at,
        completed_at=attempt.completed_at,
        timeout_at=attempt.timeout_at,
        created_at=attempt.created_at,
        updated_at=attempt.updated_at,
    )


def _video_to_view(
    video: Video, latest_attempt: VideoAnalysisAttempt | None = None
) -> VideoView:
    return VideoView(
        id=video.id,
        set_id=video.set_id,
        exercise_slug=video.exercise_slug,
        quota_bucket=video.quota_bucket,
        source=video.source.value,
        slot_type=video.slot_type.value,
        upload_status=video.upload_status.value,
        object_key=video.object_key,
        content_type=video.content_type,
        duration_seconds=video.duration_seconds,
        declared_bytes=int(video.declared_bytes),
        reserved_bytes=int(video.reserved_bytes),
        actual_bytes=(
            int(video.actual_bytes) if video.actual_bytes is not None else None
        ),
        reservation_expires_at=video.reservation_expires_at,
        replaced_by_video_id=video.replaced_by_video_id,
        deleted_at=video.deleted_at,
        created_at=video.created_at,
        updated_at=video.updated_at,
        latest_attempt=(
            _attempt_to_view(latest_attempt) if latest_attempt is not None else None
        ),
    )


def _fetch_owned_set(set_id: UUID, user_id: str, session: Session) -> WorkoutSet:
    workout_set = session.execute(
        select(WorkoutSet).where(
            WorkoutSet.id == set_id,
            WorkoutSet.owner_id == UUID(user_id),
        )
    ).scalar_one_or_none()
    if workout_set is None or str(workout_set.owner_id) != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return workout_set


def _fetch_video_exercise(
    exercise_id: UUID, user_id: str, session: Session
) -> Exercise:
    exercise = session.execute(
        select(Exercise).where(
            Exercise.id == exercise_id,
            Exercise.owner_id.is_(None) | (Exercise.owner_id == UUID(user_id)),
        )
    ).scalar_one_or_none()
    if exercise is None:
        raise HTTPException(status_code=404, detail="Not found")
    if exercise.slug in VIDEO_EXCLUDED_SLUGS:
        raise HTTPException(
            status_code=422,
            detail=f"Video capture is not supported for {exercise.slug}",
        )
    return exercise


def _fetch_owned_video(
    video_id: UUID,
    user_id: str,
    session: Session,
    *,
    for_update: bool = False,
    allow_deleted: bool = False,
) -> Video:
    stmt = select(Video).where(
        Video.id == video_id,
        Video.owner_id == UUID(user_id),
    )
    if for_update:
        stmt = stmt.with_for_update()
    video = session.execute(stmt).scalar_one_or_none()
    if video is None or str(video.owner_id) != user_id:
        raise HTTPException(status_code=404, detail="Not found")
    if not allow_deleted and video.upload_status == VideoUploadStatus.deleted:
        raise HTTPException(status_code=404, detail="Not found")
    return video


def _latest_attempt(
    session: Session, video_id: UUID, owner_id: UUID
) -> VideoAnalysisAttempt | None:
    return (
        session.execute(
            select(VideoAnalysisAttempt)
            .where(
                VideoAnalysisAttempt.video_id == video_id,
                VideoAnalysisAttempt.owner_id == owner_id,
            )
            .order_by(VideoAnalysisAttempt.attempt_number.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def _demote_existing_slot(
    session: Session,
    *,
    owner_id: UUID,
    exercise_slug: str,
    slot_type: VideoSlotType,
    exclude_video_id: UUID | None,
    now: datetime,
) -> None:
    if slot_type == VideoSlotType.regular:
        return
    stmt = select(Video).where(
        Video.owner_id == owner_id,
        Video.exercise_slug == exercise_slug,
        Video.slot_type == slot_type,
        Video.upload_status.in_((VideoUploadStatus.reserved, VideoUploadStatus.stored)),
    )
    if exclude_video_id is not None:
        stmt = stmt.where(Video.id != exclude_video_id)
    existing = session.execute(stmt.with_for_update()).scalars().all()
    for row in existing:
        row.slot_type = VideoSlotType.regular
        row.updated_at = now
    if existing:
        session.flush()


def _find_oldest_replaceable_upload(session: Session, owner_id: UUID) -> Video | None:
    active_video_ids_subquery = select(VideoAnalysisAttempt.video_id).where(
        VideoAnalysisAttempt.owner_id == owner_id,
        VideoAnalysisAttempt.status.in_(
            (ProcessingStatus.queued, ProcessingStatus.processing)
        ),
    )
    return (
        session.execute(
            select(Video)
            .where(
                Video.owner_id == owner_id,
                Video.source == VideoSource.upload,
                Video.slot_type == VideoSlotType.regular,
                Video.upload_status.in_(
                    (VideoUploadStatus.reserved, VideoUploadStatus.stored)
                ),
                Video.id.not_in(active_video_ids_subquery),
            )
            .order_by(Video.created_at.asc(), Video.id.asc())
            .limit(1)
            .with_for_update()
        )
        .scalars()
        .first()
    )


def _upload_target_view(target: UploadTarget) -> UploadTargetView:
    return UploadTargetView(
        object_key=target.object_key,
        upload_url=target.upload_url,
        method=target.method,
        expires_in_seconds=target.expires_in_seconds,
    )


# --- Endpoints ---


@video_router.get("/videos/quota", response_model=QuotaView)
def get_video_quota(
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> QuotaView:
    """Return the caller's live/upload item counts and per-lift storage usage."""
    usage = compute_quota_usage(session, UUID(user_id))
    return QuotaView(
        total_used_bytes=usage.total_used_bytes,
        total_reserved_bytes=usage.total_reserved_bytes,
        total_limit_bytes=usage.total_limit_bytes,
        buckets=[
            BucketQuotaView(
                bucket=b.bucket,
                used_bytes=b.used_bytes,
                reserved_bytes=b.reserved_bytes,
                limit_bytes=b.limit_bytes,
            )
            for b in usage.buckets.values()
        ],
        live_count=usage.live_count,
        live_limit=usage.live_limit,
        upload_count=usage.upload_count,
        upload_limit=usage.upload_limit,
    )


@video_router.post(
    "/videos/reservations",
    response_model=ReserveVideoResponse,
    status_code=201,
)
def reserve_video(
    payload: ReserveVideoRequest,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
) -> ReserveVideoResponse:
    """Atomically reserve quota before uploading or recording a video."""
    owner_uuid = UUID(user_id)
    now = datetime.now(UTC)

    workout_set = _fetch_owned_set(payload.set_id, user_id, session)
    exercise = _fetch_video_exercise(workout_set.exercise_id, user_id, session)
    bucket = quota_bucket_for_exercise(exercise.slug)

    ensure_quota_lock(session, owner_uuid)
    reclaim_expired_reservations(session, owner_uuid, storage, now=now)
    timeout_expired_attempts(session, owner_id=owner_uuid, now=now)

    usage = compute_quota_usage(session, owner_uuid)
    candidate_to_replace: Video | None = None
    freed_bucket = 0
    freed_total = 0

    if payload.source == VideoSource.live:
        if usage.live_count >= usage.live_limit:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Live video limit of {usage.live_limit} reached; "
                    "delete a live video before recording another."
                ),
            )
    else:
        if usage.upload_count >= usage.upload_limit:
            if not payload.replace_oldest or payload.slot_type != VideoSlotType.regular:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Uploaded video limit of {usage.upload_limit} reached; "
                        "delete an upload or allow oldest regular replacement."
                    ),
                )
            candidate_to_replace = _find_oldest_replaceable_upload(session, owner_uuid)
            if candidate_to_replace is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Uploaded video limit reached and no replaceable regular "
                        "upload without active processing was found."
                    ),
                )
            candidate_bytes = (
                int(candidate_to_replace.actual_bytes or 0)
                if candidate_to_replace.upload_status == VideoUploadStatus.stored
                else int(candidate_to_replace.reserved_bytes)
            )
            freed_total = candidate_bytes
            if candidate_to_replace.quota_bucket == bucket:
                freed_bucket = candidate_bytes

    # Safe default when replacement cannot fit: preserve the existing video.
    if not fits_within_quota(
        usage,
        bucket=bucket,
        additional_bytes=payload.declared_bytes,
        freed_bucket_bytes=freed_bucket,
        freed_total_bytes=freed_total,
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Insufficient storage quota in '{bucket}' bucket or 10 GB total "
                "limit; existing videos have been retained."
            ),
        )

    new_video_id = uuid4()
    object_key = f"users/{user_id}/videos/{new_video_id}"

    upload_target_view: UploadTargetView | None = None
    if storage.is_configured:
        try:
            target = storage.create_upload_target(
                object_key,
                content_type=payload.content_type,
                max_bytes=payload.declared_bytes,
            )
            upload_target_view = _upload_target_view(target)
        except StorageUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc))

    replaced_video_id: UUID | None = None
    if candidate_to_replace is not None:
        if storage.is_configured:
            try:
                storage.delete(candidate_to_replace.object_key)
            except StorageObjectNotFoundError:
                pass
            except StorageError:
                raise HTTPException(
                    status_code=503,
                    detail="Unable to delete replaced video from object storage",
                )
        candidate_to_replace.upload_status = VideoUploadStatus.deleted
        candidate_to_replace.reserved_bytes = 0
        candidate_to_replace.reservation_expires_at = None
        candidate_to_replace.replaced_by_video_id = new_video_id
        candidate_to_replace.deleted_at = now
        candidate_to_replace.updated_at = now
        replaced_video_id = candidate_to_replace.id
        session.flush()

    _demote_existing_slot(
        session,
        owner_id=owner_uuid,
        exercise_slug=exercise.slug,
        slot_type=payload.slot_type,
        exclude_video_id=None,
        now=now,
    )

    video = Video(
        id=new_video_id,
        owner_id=owner_uuid,
        set_id=workout_set.id,
        exercise_slug=exercise.slug,
        quota_bucket=bucket,
        source=payload.source,
        slot_type=payload.slot_type,
        upload_status=VideoUploadStatus.reserved,
        object_key=object_key,
        content_type=payload.content_type,
        duration_seconds=payload.duration_seconds,
        declared_bytes=payload.declared_bytes,
        reserved_bytes=payload.declared_bytes,
        actual_bytes=None,
        reservation_expires_at=now + timedelta(seconds=DEFAULT_RESERVATION_TTL_SECONDS),
        created_at=now,
        updated_at=now,
    )
    session.add(video)
    session.flush()

    return ReserveVideoResponse(
        video=_video_to_view(video),
        replaced_video_id=replaced_video_id,
        upload_target=upload_target_view,
    )


@video_router.post(
    "/videos/{video_id}/finalize",
    response_model=VideoView,
    responses={
        409: {"description": "Reservation expired, missing object, or over quota"},
        503: {"description": "Object storage backend unavailable"},
    },
)
def finalize_video(
    video_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
) -> VideoView | JSONResponse:
    """Confirm stored upload and reconcile reserved bytes to actual stored size."""
    video_uuid = _parse_uuid(video_id)
    owner_uuid = UUID(user_id)
    now = datetime.now(UTC)

    ensure_quota_lock(session, owner_uuid)
    video = _fetch_owned_video(video_uuid, user_id, session, for_update=True)

    if video.upload_status != VideoUploadStatus.reserved:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot finalize video in '{video.upload_status.value}' state",
        )

    if video.reservation_expires_at is not None and video.reservation_expires_at <= now:
        if storage.is_configured:
            try:
                storage.delete(video.object_key)
            except (StorageObjectNotFoundError, StorageError):
                pass
        video.upload_status = VideoUploadStatus.released
        video.reserved_bytes = 0
        video.reservation_expires_at = None
        video.updated_at = now
        session.flush()
        return JSONResponse(
            status_code=409,
            content={"detail": "Upload reservation expired and has been released"},
        )

    if not storage.is_configured:
        raise HTTPException(
            status_code=503,
            detail="Object storage backend is not configured",
        )

    try:
        actual_bytes = storage.head_size(video.object_key)
    except StorageObjectNotFoundError:
        video.upload_status = VideoUploadStatus.released
        video.reserved_bytes = 0
        video.reservation_expires_at = None
        video.updated_at = now
        session.flush()
        return JSONResponse(
            status_code=409,
            content={"detail": "Uploaded object not found; reservation released"},
        )
    except StorageUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    if actual_bytes <= 0:
        try:
            storage.delete(video.object_key)
        except (StorageObjectNotFoundError, StorageError):
            pass
        video.upload_status = VideoUploadStatus.released
        video.reserved_bytes = 0
        video.actual_bytes = actual_bytes
        video.reservation_expires_at = None
        video.updated_at = now
        session.flush()
        return JSONResponse(
            status_code=409,
            content={"detail": "Uploaded object is empty; reservation released"},
        )

    delta = actual_bytes - int(video.declared_bytes)
    if delta > 0:
        usage = compute_quota_usage(session, owner_uuid)
        if not fits_within_quota(
            usage, bucket=video.quota_bucket, additional_bytes=delta
        ):
            try:
                storage.delete(video.object_key)
            except (StorageObjectNotFoundError, StorageError):
                pass
            video.upload_status = VideoUploadStatus.released
            video.reserved_bytes = 0
            video.actual_bytes = actual_bytes
            video.reservation_expires_at = None
            video.updated_at = now
            session.flush()
            return JSONResponse(
                status_code=409,
                content={
                    "detail": (
                        "Actual uploaded size exceeds available storage quota; "
                        "object removed and reservation released"
                    )
                },
            )

    video.actual_bytes = actual_bytes
    video.reserved_bytes = actual_bytes
    video.upload_status = VideoUploadStatus.stored
    video.reservation_expires_at = None
    video.updated_at = now
    session.flush()

    return _video_to_view(video, _latest_attempt(session, video.id, owner_uuid))


@video_router.post("/videos/{video_id}/release", response_model=VideoView)
def release_video_reservation(
    video_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
) -> VideoView:
    """Release a pending reservation after client upload failure or cancellation."""
    video_uuid = _parse_uuid(video_id)
    owner_uuid = UUID(user_id)
    now = datetime.now(UTC)

    ensure_quota_lock(session, owner_uuid)
    video = _fetch_owned_video(video_uuid, user_id, session, for_update=True)
    if video.upload_status != VideoUploadStatus.reserved:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot release video in '{video.upload_status.value}' state",
        )

    if storage.is_configured:
        try:
            storage.delete(video.object_key)
        except (StorageObjectNotFoundError, StorageUnavailableError):
            pass

    video.upload_status = VideoUploadStatus.released
    video.reserved_bytes = 0
    video.reservation_expires_at = None
    video.updated_at = now
    session.flush()
    return _video_to_view(video)


@video_router.post("/videos/reservations/reclaim", response_model=ReclaimResponse)
def reclaim_user_reservations(
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
) -> ReclaimResponse:
    """Release any expired abandoned video reservations owned by the caller."""
    owner_uuid = UUID(user_id)
    ensure_quota_lock(session, owner_uuid)
    count, reclaimed_bytes = reclaim_expired_reservations(session, owner_uuid, storage)
    return ReclaimResponse(reclaimed_count=count, reclaimed_bytes=reclaimed_bytes)


@video_router.get("/videos", response_model=list[VideoView])
def list_videos(
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    source: Annotated[VideoSource | None, Query()] = None,
    slot_type: Annotated[VideoSlotType | None, Query()] = None,
    exercise_slug: Annotated[str | None, Query()] = None,
    set_id: Annotated[UUID | None, Query()] = None,
    include_deleted: Annotated[bool, Query()] = False,
) -> list[VideoView]:
    """List the caller's videos with optional source, slot, or set filters."""
    owner_uuid = UUID(user_id)
    stmt = select(Video).where(Video.owner_id == owner_uuid)
    if not include_deleted:
        stmt = stmt.where(Video.upload_status != VideoUploadStatus.deleted)
    if source is not None:
        stmt = stmt.where(Video.source == source)
    if slot_type is not None:
        stmt = stmt.where(Video.slot_type == slot_type)
    if exercise_slug is not None:
        stmt = stmt.where(Video.exercise_slug == exercise_slug)
    if set_id is not None:
        stmt = stmt.where(Video.set_id == set_id)
    videos = (
        session.execute(stmt.order_by(Video.created_at.desc(), Video.id.desc()))
        .scalars()
        .all()
    )
    return [
        _video_to_view(v, _latest_attempt(session, v.id, owner_uuid)) for v in videos
    ]


@video_router.get("/videos/{video_id}", response_model=VideoView)
def get_video(
    video_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> VideoView:
    """Return metadata and latest processing attempt for a caller-owned video."""
    video_uuid = _parse_uuid(video_id)
    owner_uuid = UUID(user_id)
    video = _fetch_owned_video(video_uuid, user_id, session)
    return _video_to_view(video, _latest_attempt(session, video.id, owner_uuid))


@video_router.patch("/videos/{video_id}/slot", response_model=VideoView)
def update_video_slot(
    video_id: str,
    payload: UpdateSlotRequest,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> VideoView:
    """Assign a video to the PR, previous-session, or regular slot for its lift."""
    video_uuid = _parse_uuid(video_id)
    owner_uuid = UUID(user_id)
    now = datetime.now(UTC)

    ensure_quota_lock(session, owner_uuid)
    video = _fetch_owned_video(video_uuid, user_id, session, for_update=True)
    if video.upload_status not in (
        VideoUploadStatus.reserved,
        VideoUploadStatus.stored,
    ):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot update slot for video in '{video.upload_status.value}' state",
        )

    _demote_existing_slot(
        session,
        owner_id=owner_uuid,
        exercise_slug=video.exercise_slug,
        slot_type=payload.slot_type,
        exclude_video_id=video.id,
        now=now,
    )
    video.slot_type = payload.slot_type
    video.updated_at = now
    session.flush()
    return _video_to_view(video, _latest_attempt(session, video.id, owner_uuid))


@video_router.delete("/videos/{video_id}", status_code=204)
def delete_video(
    video_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
) -> None:
    """Delete a video while retaining the workout, set, and any saved analysis."""
    video_uuid = _parse_uuid(video_id)
    owner_uuid = UUID(user_id)
    now = datetime.now(UTC)

    ensure_quota_lock(session, owner_uuid)
    video = _fetch_owned_video(video_uuid, user_id, session, for_update=True)

    if storage.is_configured and video.upload_status in (
        VideoUploadStatus.reserved,
        VideoUploadStatus.stored,
    ):
        try:
            storage.delete(video.object_key)
        except StorageObjectNotFoundError:
            pass
        except StorageError:
            raise HTTPException(
                status_code=503,
                detail="Unable to delete video from object storage",
            )

    active_attempts = (
        session.execute(
            select(VideoAnalysisAttempt)
            .where(
                VideoAnalysisAttempt.video_id == video.id,
                VideoAnalysisAttempt.owner_id == owner_uuid,
                VideoAnalysisAttempt.status.in_(
                    (ProcessingStatus.queued, ProcessingStatus.processing)
                ),
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for attempt in active_attempts:
        attempt.status = ProcessingStatus.failed
        attempt.failure_reason = "video_deleted"
        attempt.failure_message = "Video was deleted by the user."
        attempt.lease_expires_at = None
        attempt.completed_at = now
        attempt.updated_at = now

    video.upload_status = VideoUploadStatus.deleted
    video.reserved_bytes = 0
    video.reservation_expires_at = None
    video.deleted_at = now
    video.updated_at = now
    session.flush()


@video_router.post(
    "/videos/{video_id}/attempts",
    response_model=AttemptView,
    status_code=201,
    responses={
        409: {"description": "Video not stored or active attempt already exists"},
        503: {"description": "Failed to enqueue analysis job"},
    },
)
def queue_analysis_attempt(
    video_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
    queue: Annotated[ProcessingQueue, Depends(get_processing_queue)],
) -> AttemptView | JSONResponse:
    """Queue (or retry) analysis for a stored video; only one active attempt allowed."""
    video_uuid = _parse_uuid(video_id)
    owner_uuid = UUID(user_id)
    now = datetime.now(UTC)

    video = _fetch_owned_video(video_uuid, user_id, session, for_update=True)
    if video.upload_status != VideoUploadStatus.stored:
        raise HTTPException(
            status_code=409,
            detail="Analysis can only be queued for stored videos",
        )

    timeout_expired_attempts(session, owner_id=owner_uuid, video_id=video.id, now=now)

    active = session.execute(
        select(VideoAnalysisAttempt).where(
            VideoAnalysisAttempt.video_id == video.id,
            VideoAnalysisAttempt.owner_id == owner_uuid,
            VideoAnalysisAttempt.status.in_(
                (ProcessingStatus.queued, ProcessingStatus.processing)
            ),
        )
    ).scalar_one_or_none()
    if active is not None:
        raise HTTPException(
            status_code=409,
            detail="Video already has an active analysis attempt",
        )

    attempt = VideoAnalysisAttempt(
        id=uuid4(),
        video_id=video.id,
        owner_id=owner_uuid,
        set_id=video.set_id,
        attempt_number=next_attempt_number(session, video.id, owner_uuid),
        status=ProcessingStatus.queued,
        queued_at=now,
        timeout_at=now + timedelta(seconds=MAX_PROCESSING_SECONDS),
        created_at=now,
        updated_at=now,
    )
    session.add(attempt)
    try:
        session.flush()
    except IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Video already has an active analysis attempt",
        )

    try:
        queue.enqueue(attempt.id, video_id=video.id, owner_id=owner_uuid)
    except QueueEnqueueError as exc:
        attempt.status = ProcessingStatus.failed
        attempt.failure_reason = "enqueue_error"
        attempt.failure_message = str(exc)[:1000] or "Failed to enqueue analysis job."
        attempt.completed_at = datetime.now(UTC)
        attempt.updated_at = attempt.completed_at
        session.flush()
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "Failed to enqueue analysis job; workout and video retained. "
                    "You may retry."
                )
            },
        )

    return _attempt_to_view(attempt)


@video_router.get("/videos/{video_id}/attempts", response_model=list[AttemptView])
def list_analysis_attempts(
    video_id: str,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> list[AttemptView]:
    """List analysis attempts for a caller-owned video, newest first."""
    video_uuid = _parse_uuid(video_id)
    owner_uuid = UUID(user_id)
    _fetch_owned_video(video_uuid, user_id, session, allow_deleted=True)
    rows = (
        session.execute(
            select(VideoAnalysisAttempt)
            .where(
                VideoAnalysisAttempt.video_id == video_uuid,
                VideoAnalysisAttempt.owner_id == owner_uuid,
            )
            .order_by(VideoAnalysisAttempt.attempt_number.desc())
        )
        .scalars()
        .all()
    )
    return [_attempt_to_view(row) for row in rows]


@video_router.post(
    "/videos/{video_id}/manual-analysis",
    response_model=ManualAnalysisView,
)
def save_manual_analysis_from_video(
    video_id: str,
    payload: ManualAnalysisFromVideoRequest,
    user_id: Annotated[str, Depends(security.current_user_id)],
    session: Annotated[Session, Depends(user_session)],
) -> ManualAnalysisView:
    """Record manual analysis values for the video's set while retaining the video."""
    video_uuid = _parse_uuid(video_id)
    owner_uuid = UUID(user_id)
    now = datetime.now(UTC)

    video = _fetch_owned_video(video_uuid, user_id, session)
    if video.exercise_slug not in SUPPORTED_ANALYSIS_SLUGS:
        supported = ", ".join(sorted(SUPPORTED_ANALYSIS_SLUGS))
        raise HTTPException(
            status_code=422,
            detail=f"Analysis is only supported for: {supported}",
        )

    timeout_expired_attempts(session, owner_id=owner_uuid, video_id=video.id, now=now)

    row = session.execute(
        select(SetAnalysis).where(
            SetAnalysis.set_id == video.set_id,
            SetAnalysis.owner_id == owner_uuid,
        )
    ).scalar_one_or_none()
    if row is None:
        row = SetAnalysis(
            id=uuid4(),
            set_id=video.set_id,
            owner_id=owner_uuid,
            exercise_slug=video.exercise_slug,
            status=AnalysisStatus.manual,
            include_in_progress=payload.include_in_progress,
            unavailable_reason=None,
            unavailable_message=None,
            validated_reps=None,
            rom_passed_reps=payload.rom_passed_reps,
            primary_angle_deg=payload.primary_angle_deg,
            secondary_angle_deg=payload.secondary_angle_deg,
            hip_travel=payload.hip_travel,
            rep_speed_mps=payload.rep_speed_mps,
            confidence=None,
            rule_checks=None,
            feedback=payload.feedback,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        row.exercise_slug = video.exercise_slug
        row.status = AnalysisStatus.manual
        row.include_in_progress = payload.include_in_progress
        row.unavailable_reason = None
        row.unavailable_message = None
        row.validated_reps = None
        row.rom_passed_reps = payload.rom_passed_reps
        row.primary_angle_deg = payload.primary_angle_deg
        row.secondary_angle_deg = payload.secondary_angle_deg
        row.hip_travel = payload.hip_travel
        row.rep_speed_mps = payload.rep_speed_mps
        row.confidence = None
        row.rule_checks = None
        row.feedback = payload.feedback
        row.updated_at = now
    session.flush()

    return ManualAnalysisView(
        id=row.id,
        set_id=row.set_id,
        video_id=video.id,
        exercise_slug=row.exercise_slug,
        status=row.status.value,
        include_in_progress=row.include_in_progress,
        validated_reps=row.validated_reps,
        rom_passed_reps=row.rom_passed_reps,
        primary_angle_deg=row.primary_angle_deg,
        secondary_angle_deg=row.secondary_angle_deg,
        hip_travel=row.hip_travel,
        rep_speed_mps=row.rep_speed_mps,
        feedback=row.feedback,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
